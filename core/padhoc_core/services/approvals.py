"""Who may see and decide an approval request, and the decision itself.

A decision is a person's: a logged-in owner, admin or approver, or somebody in a connected app
whose server passes it on with an approval key (ADR 0017). Both land here and meet the same
checks on the file. The key adds three: it names the person, it repeats the fingerprint that
person was shown, and the file is within what an admin allowed the key.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.config import Settings
from padhoc_core.db.models import Approval, Delivery, Rendition, Snapshot, Workspace
from padhoc_core.enums import ApprovalStatus, DeliveryStatus, NotificationType
from padhoc_core.errors import Forbidden, InvalidState, NotFound, ValidationFailed
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import Principal, check_length, parse_uuid


@dataclass(frozen=True, slots=True)
class DecidedBy:
    """A person in a connected app, as that app names them: its own id and a name to show."""

    id: str
    name: str


# --- reading ----------------------------------------------------------------------------------


def _visible(query: Select[Any], principal: Principal) -> Select[Any]:
    """An approval key sees the requests of its destinations, sources and purposes. The scope is
    part of the query, so a page is never short because others were filtered out after it."""
    if principal.token is None:
        return query
    scopes = principal.token.scopes
    if destinations := scopes.get("destination_ids"):
        query = query.where(Approval.destination_id.in_([uuid.UUID(d) for d in destinations]))
    if purposes := scopes.get("purposes"):
        query = query.where(Snapshot.purpose.in_(purposes))
    if sources := scopes.get("source_ids"):
        query = query.where(Snapshot.source_id.in_([uuid.UUID(s) for s in sources]))
    return query


async def list_approvals(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    principal: Principal,
    *,
    status: str | None = ApprovalStatus.PENDING,
    delivery_id: str | None = None,
    limit: int = 50,
) -> list[Approval]:
    principal.require_approval_reader()
    query = (
        select(Approval)
        .join(Snapshot, Snapshot.id == Approval.snapshot_id)
        .where(Approval.workspace_id == workspace_id)
    )
    if status:
        query = query.where(Approval.status == status)
    if delivery_id:
        query = query.where(Approval.delivery_id == parse_uuid(delivery_id, "delivery"))
    result = await session.execute(
        _visible(query, principal)
        .order_by(Approval.created_at.desc())
        .limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


async def get_approval(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    principal: Principal,
    approval_id: str | uuid.UUID,
) -> Approval:
    """One request. Outside a key's scope it does not exist, as for every other token."""
    principal.require_approval_reader()
    query = (
        select(Approval)
        .join(Snapshot, Snapshot.id == Approval.snapshot_id)
        .where(
            Approval.workspace_id == workspace_id,
            Approval.id == parse_uuid(approval_id, "approval"),
        )
    )
    result = await session.execute(_visible(query, principal))
    approval: Approval | None = result.scalar_one_or_none()
    if approval is None:
        raise NotFound("approval not found")
    return approval


def over_row_cap(principal: Principal, rows: int | None) -> bool:
    """Whether a file is larger than an admin lets this key decide on. The app still shows it,
    with the link to Padhoc, where a logged-in person decides."""
    cap = principal.max_delivery_rows
    return principal.is_approval_key and cap is not None and (rows or 0) > cap


async def leaving_rows(session: AsyncSession, approval: Approval, snapshot: Snapshot) -> int | None:
    if approval.rendition_id is None:
        return snapshot.row_count
    rendition = await session.get(Rendition, approval.rendition_id)
    return rendition.row_count if rendition is not None else snapshot.row_count


# --- deciding ---------------------------------------------------------------------------------


def _check_decider(
    principal: Principal, decided_by: DecidedBy | None, fingerprint: str | None
) -> DecidedBy | None:
    """A key says who decided and on which file; a logged-in person is who they are."""
    if not principal.is_approval_key:
        if decided_by is not None:
            raise ValidationFailed("decided_by is for approval keys; you decide as yourself")
        return None
    if decided_by is None or not decided_by.id.strip() or not decided_by.name.strip():
        raise ValidationFailed(
            "name the person who decided: decided_by with your id and their name",
            code="decided_by_required",
        )
    check_length(decided_by.id, "decided_by.id", 200)
    check_length(decided_by.name, "decided_by.name", 200)
    if not fingerprint:
        raise ValidationFailed(
            "send the fingerprint of the file that person was shown", code="fingerprint_required"
        )
    return DecidedBy(id=decided_by.id.strip(), name=decided_by.name.strip())


async def decide(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    approval: Approval,
    approve: bool,
    comment: str | None,
    fingerprint: str | None = None,
    decided_by: DecidedBy | None = None,
) -> tuple[Approval, Delivery]:
    principal.require_approver()
    person = _check_decider(principal, decided_by, fingerprint)
    comment = (comment or "").strip() or None
    check_length(comment, "comment", 4000)
    # The same request may be open in the console and in an app: the second decision waits for
    # the first and then finds it decided.
    await session.refresh(approval, with_for_update=True)
    if approval.status != ApprovalStatus.PENDING:
        raise InvalidState(f"approval is already {approval.status}", code="approval_not_pending")
    if fingerprint is not None and fingerprint != approval.fingerprint:
        raise InvalidState(
            "this is not the file that was shown; read the request again",
            code="fingerprint_mismatch",
        )
    delivery = await deliveries_service.get_delivery(session, workspace.id, approval.delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, workspace.id, approval.snapshot_id)
    destination = await destinations_service.get_destination(
        session, workspace.id, approval.destination_id
    )

    if approve:
        if over_row_cap(principal, await leaving_rows(session, approval, snapshot)):
            raise Forbidden(
                f"this key may approve at most {principal.max_delivery_rows:,} rows; a logged-in "
                "owner, admin or approver decides on this file in Padhoc",
                code="row_cap_exceeded",
            )
        snapshots_service.require_deliverable(snapshot)
        current = await deliveries_service.approved_fingerprint(session, approval, snapshot)
        if current != approval.fingerprint:
            raise InvalidState(
                "what would leave changed since this approval was requested",
                code="fingerprint_mismatch",
            )
        destinations_service.check_compatibility(destination, snapshot)
        approval.status = ApprovalStatus.APPROVED
        await deliveries_service.start_delivery(session, delivery, destination)
        action = "approval.approved"
    else:
        approval.status = ApprovalStatus.REJECTED
        delivery.status = DeliveryStatus.REJECTED
        action = "approval.rejected"
    if person is not None:
        assert principal.token is not None
        approval.decided_by_token_id = principal.token.id
        approval.decided_via = principal.token.name
        approval.decided_by_ref = person.id
        approval.decided_by_name = person.name
    else:
        assert principal.user is not None
        approval.decided_by_user_id = principal.user.id
    approval.decided_at = datetime.now(UTC)
    approval.comment = comment
    details: dict[str, Any] = {
        "delivery_id": str(delivery.id),
        "snapshot_id": str(snapshot.id),
        "snapshot_number": snapshot.number,
        "fingerprint": approval.fingerprint,
        "rendition_id": str(approval.rendition_id) if approval.rendition_id else None,
        "destination": destination.slug,
        "list_name": delivery.list_name,
        "rows": snapshot.row_count,
        "comment": approval.comment,
    }
    if person is not None:
        # The app's word, kept apart from the actor: Padhoc knows the key, not the person.
        details["decided_by"] = {
            "id": person.id,
            "name": person.name,
            "according_to": approval.decided_via,
        }
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action=action,
        object_type="approval",
        object_id=approval.id,
        details=details,
    )
    said = "Approved" if approve else "Rejected"
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.APPROVAL_DECIDED,
        title=f"{said}: snapshot #{snapshot.number} to {destination.name}",
        body=f"The delivery of snapshot #{snapshot.number} to {destination.name} as "
        f"{delivery.list_name!r} was {said.lower()}.",
        link=review_url(settings, workspace.id, approval.id),
        snapshot_id=snapshot.id,
        delivery_id=delivery.id,
        approval_id=approval.id,
    )
    return approval, delivery


def review_url(settings: Settings, workspace_id: uuid.UUID, approval_id: uuid.UUID) -> str:
    """The page in the console where a logged-in person decides. It opens the request and
    approves nothing by itself, so it is safe to hand to an agent or an app."""
    return f"{settings.base_url.rstrip('/')}/w/{workspace_id}/approvals/{approval_id}"
