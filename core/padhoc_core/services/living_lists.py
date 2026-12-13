"""Living lists (ADR 0011): a saved definition an agent refreshes when it decides to.

Saving moves nothing: it stores a validated query, a purpose, a list name and optionally a
destination. Each refresh seals a new snapshot of that query as a child of the previous one, so
its report says who entered and who left. When the list names a destination, the delivery is
requested as soon as the snapshot is sealed, on behalf of whoever asked for the refresh, and
then the destination's rules (ADR 0010) or a person decide on that exact file. Padhoc keeps no
schedule: an agent's routine or cron calls ``refresh_list``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import (
    ApiToken,
    Delivery,
    Destination,
    LivingList,
    Snapshot,
    Source,
    User,
    Workspace,
)
from padhoc_core.definitions import ListDefinition
from padhoc_core.enums import ApprovalStatus, DestinationState, SnapshotStatus
from padhoc_core.errors import Forbidden, InvalidState, NotFound, PadhocError, ValidationFailed
from padhoc_core.services import approval_rules
from padhoc_core.services import auth as auth_service
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import queries as queries_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import Principal, WorkspacePolicy, check_length, slugify
from padhoc_core.storage import Storage

SERIES_LENGTH = 10
MAX_DESCRIPTION = 2000


def _now() -> datetime:
    return datetime.now(UTC)


async def get_list(
    session: AsyncSession, workspace_id: uuid.UUID, ref: str | uuid.UUID
) -> LivingList:
    living: LivingList | None = None
    text = str(ref).strip()
    try:
        living = await session.get(LivingList, uuid.UUID(text))
    except ValueError:
        result = await session.execute(
            select(LivingList).where(
                LivingList.workspace_id == workspace_id, LivingList.slug == slugify(text)
            )
        )
        living = result.scalar_one_or_none()
    if living is None or living.workspace_id != workspace_id:
        raise NotFound(f"list {ref!r} not found", code="unknown_list")
    return living


async def list_lists(
    session: AsyncSession, workspace_id: uuid.UUID, *, include_archived: bool = False
) -> list[LivingList]:
    query = select(LivingList).where(LivingList.workspace_id == workspace_id)
    if not include_archived:
        query = query.where(LivingList.archived_at.is_(None))
    result = await session.execute(query.order_by(LivingList.name))
    return list(result.scalars())


async def save_list(
    session: AsyncSession,
    workspace: Workspace,
    policy: WorkspacePolicy,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    query: str | None = None,
    definition: ListDefinition | dict[str, Any] | None = None,
    name: str,
    description: str | None,
    destination_ref: str | None,
    ttl_days: int | None,
) -> LivingList:
    """Create a list, or change the definition of the list with the same name. A list is SQL
    (``query``) or a structured ``definition`` (ADR 0013)."""
    name = name.strip()
    if not name or len(name) > 120:
        raise ValidationFailed("name must be 1-120 characters")
    check_length(description, "description", MAX_DESCRIPTION)
    prepared = await queries_service.prepare(
        session,
        workspace,
        principal,
        source=source,
        purpose=purpose,
        sql=query,
        definition=definition,
    )
    destination = (
        await _usable_destination(session, workspace, principal, source, destination_ref)
        if destination_ref
        else None
    )
    if ttl_days is not None and not 1 <= ttl_days <= policy.max_ttl_days:
        raise ValidationFailed(f"ttl_days must be between 1 and {policy.max_ttl_days}")

    slug = slugify(name)
    found = await session.execute(
        select(LivingList).where(LivingList.workspace_id == workspace.id, LivingList.slug == slug)
    )
    living = found.scalar_one_or_none()
    saved = {
        "purpose": purpose,
        "query": prepared.query_text,
        "definition": prepared.definition,
        "destination_id": str(destination.id) if destination else None,
    }
    if living is None:
        living = LivingList(
            workspace_id=workspace.id,
            slug=slug,
            name=name,
            source_id=source.id,
            created_by_token_id=principal.token.id if principal.token else None,
            created_by_user_id=principal.user.id if principal.user else None,
        )
        session.add(living)
        before: dict[str, Any] | None = None
    else:
        if living.source_id != source.id:
            raise ValidationFailed(
                "a list keeps its source; save it under another name", code="list_source_fixed"
            )
        before = _definition(living)
        if before != saved:
            living.version += 1
        living.archived_at = None
    living.name = name
    living.description = (description or "").strip() or None
    living.purpose = purpose
    living.query = prepared.query_text
    living.definition = prepared.definition
    living.destination_id = destination.id if destination else None
    living.ttl_days = ttl_days
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="list.saved",
        object_type="list",
        object_id=living.id,
        details={"name": name, "version": living.version, "before": before, "after": saved},
    )
    return living


def _definition(living: LivingList) -> dict[str, Any]:
    return {
        "purpose": living.purpose,
        "query": living.query,
        "definition": living.definition,
        "destination_id": str(living.destination_id) if living.destination_id else None,
    }


async def _usable_destination(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    source: Source,
    ref: str,
) -> Destination:
    destination = await destinations_service.get_destination(session, workspace.id, ref)
    if not principal.allowed_destination(destination.id):
        raise Forbidden(
            f"this token may not deliver to {destination.slug!r}", code="destination_not_allowed"
        )
    if destination.state != DestinationState.ACTIVE or not destination.enabled:
        raise ValidationFailed(
            f"destination {destination.slug!r} is not active", code="destination_not_active"
        )
    if source.key_type not in (destination.accepted_key_types or []):
        raise ValidationFailed(
            f"destination {destination.slug!r} does not accept {source.key_type} keys",
            code="key_type_not_accepted",
        )
    return destination


async def archive_list(
    session: AsyncSession, workspace: Workspace, principal: Principal, living: LivingList
) -> LivingList:
    principal.require_agent()
    living.archived_at = _now()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="list.archived",
        object_type="list",
        object_id=living.id,
        details={"name": living.name},
    )
    return living


async def last_sealed(session: AsyncSession, living: LivingList) -> Snapshot | None:
    result = await session.execute(
        select(Snapshot)
        .where(Snapshot.list_id == living.id, Snapshot.status == SnapshotStatus.SEALED)
        .order_by(Snapshot.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def refresh_list(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    policy: WorkspacePolicy,
    keyring: WorkspaceKeyring,
    principal: Principal,
    *,
    living: LivingList,
    idempotency_key: str | None,
) -> Snapshot:
    """Seal the list's query again, as a child of its last sealed snapshot."""
    principal.require_agent()
    if living.archived_at is not None:
        raise InvalidState("the list is archived; save it again to use it", code="list_archived")
    if living.destination_id is not None and not principal.allowed_destination(
        living.destination_id
    ):
        raise Forbidden("this token may not deliver to the list's destination")
    source = await session.get(Source, living.source_id)
    if source is None or source.workspace_id != workspace.id:
        raise NotFound("the list's source is gone", code="unknown_source")
    parent = await last_sealed(session, living)
    snapshot = await snapshots_service.create_snapshot(
        session,
        settings,
        workspace,
        policy,
        keyring,
        principal,
        source=source,
        purpose=living.purpose,
        sql=None if living.definition is not None else living.query,
        definition=living.definition,
        ttl_days=living.ttl_days,
        parent_ref=str(parent.id) if parent else None,
        idempotency_key=idempotency_key,
    )
    if snapshot.list_id is None:
        snapshot.list_id = living.id
        living.last_snapshot_id = snapshot.id
        living.refreshed_at = _now()
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=principal.actor(),
            action="list.refreshed",
            object_type="list",
            object_id=living.id,
            details={
                "snapshot_id": str(snapshot.id),
                "number": snapshot.number,
                "version": living.version,
                "parent_id": str(parent.id) if parent else None,
            },
        )
    return snapshot


async def deliver_after_seal(
    session: AsyncSession,
    settings: Settings,
    storage: Storage,
    keyring: WorkspaceKeyring,
    workspace: Workspace,
    snapshot: Snapshot,
) -> Delivery | None:
    """Worker side: a sealed refresh of a list with a destination asks for its delivery, with
    the scopes of whoever asked for the refresh. Anything that stops it lands in the audit log."""
    if snapshot.list_id is None:
        return None
    living = await session.get(LivingList, snapshot.list_id)
    if living is None or living.archived_at is not None or living.destination_id is None:
        return None
    destination = await session.get(Destination, living.destination_id)
    principal = await _requester(session, workspace, snapshot)
    try:
        if destination is None:
            raise NotFound("the list's destination is gone", code="unknown_destination")
        if principal is None:
            raise Forbidden("whoever asked for this refresh can no longer deliver")
        delivery, _approval = await deliveries_service.request_delivery(
            session,
            settings,
            workspace,
            principal,
            snapshot=snapshot,
            destination=destination,
            list_name=living.name,
            idempotency_key=f"list:{living.id}:{snapshot.id}",
            keyring=keyring,
            storage=storage,
        )
    except PadhocError as exc:
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=Actor.system("lists"),
            action="list.delivery_skipped",
            object_type="list",
            object_id=living.id,
            details={"snapshot_id": str(snapshot.id), "code": exc.code, "error": exc.message},
        )
        return None
    return delivery


async def _requester(
    session: AsyncSession, workspace: Workspace, snapshot: Snapshot
) -> Principal | None:
    if snapshot.created_by_token_id is not None:
        token = await session.get(ApiToken, snapshot.created_by_token_id)
        if token is None or token.revoked_at is not None:
            return None
        if token.expires_at is not None and token.expires_at <= _now():
            return None
        return Principal(token=token)
    if snapshot.created_by_user_id is not None:
        user = await session.get(User, snapshot.created_by_user_id)
        role = await auth_service.user_role_in(session, user, workspace.id) if user else None
        return Principal(user=user, role=role) if user and role else None
    return None


# --- views --------------------------------------------------------------------------------------


def list_view(
    living: LivingList,
    *,
    source: Source | None = None,
    destination: Destination | None = None,
) -> dict[str, Any]:
    return {
        "id": str(living.id),
        "slug": living.slug,
        "name": living.name,
        "description": living.description,
        "source": {"id": str(living.source_id), "slug": source.slug if source else None},
        "purpose": living.purpose,
        "definition": living.definition,
        "query": living.query,
        "version": living.version,
        "destination": {
            "id": str(destination.id),
            "slug": destination.slug,
            "name": destination.name,
            "type": destination.type,
        }
        if destination
        else None,
        "ttl_days": living.ttl_days,
        "last_snapshot_id": str(living.last_snapshot_id) if living.last_snapshot_id else None,
        "refreshed_at": living.refreshed_at.isoformat() if living.refreshed_at else None,
        "archived_at": living.archived_at.isoformat() if living.archived_at else None,
        "created_at": living.created_at.isoformat(),
    }


async def describe_list(
    session: AsyncSession, living: LivingList, *, for_agent: bool = False
) -> dict[str, Any]:
    """The definition, the last refreshes with their deliveries, and what a refresh is measured
    against: the last delivery under this name that a person approved. ``for_agent`` (tokens)
    gives perturbed counts and differences, as ``snapshots.public_view`` does."""
    source = await session.get(Source, living.source_id)
    destination = (
        await session.get(Destination, living.destination_id) if living.destination_id else None
    )
    snapshots = await session.execute(
        select(Snapshot)
        .where(Snapshot.list_id == living.id)
        .order_by(Snapshot.created_at.desc())
        .limit(SERIES_LENGTH)
    )
    series: list[dict[str, Any]] = []
    for snapshot in snapshots.scalars():
        deliveries = await deliveries_service.list_deliveries(
            session, living.workspace_id, snapshot_id=snapshot.id, limit=5
        )
        entry = snapshots_service.summary_view(snapshot, for_agent=for_agent)
        entry["diff"] = snapshots_service.report_diff(snapshot, for_agent=for_agent)
        entry["deliveries"] = []
        for delivery in deliveries:
            approval = await deliveries_service.approval_for_delivery(session, delivery.id)
            entry["deliveries"].append(
                {
                    "id": str(delivery.id),
                    "status": delivery.status,
                    "approved_by": None
                    if approval is None or approval.status != ApprovalStatus.APPROVED
                    else "rule"
                    if approval.auto
                    else "person",
                }
            )
        series.append(entry)
    base = (
        await approval_rules.last_person_approved(
            session, destination_id=living.destination_id, list_name=living.name
        )
        if living.destination_id
        else None
    )
    return {
        **list_view(living, source=source, destination=destination),
        "series": series,
        "person_approved": {
            "delivery_id": str(base[1].id),
            "snapshot_id": str(base[1].snapshot_id),
            "approved_at": (base[0].decided_at or base[0].created_at).isoformat(),
        }
        if base
        else None,
        "rules": destination.auto_approve if destination else [],
    }
