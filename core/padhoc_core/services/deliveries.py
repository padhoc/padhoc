"""Deliveries and approvals.

A delivery is one snapshot to one destination under one list name. When the destination needs
its own format, the snapshot is rendered first and the approval binds to the rendition's
fingerprint, so a person approves the bytes that leave (ADR 0009); otherwise it binds to the
snapshot's fingerprint. Every delivery waits for a human unless a rule an admin set on the
destination holds for that exact file (ADR 0010).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit, jobs
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import (
    Approval,
    Delivery,
    Destination,
    Rendition,
    Snapshot,
    Workspace,
)
from padhoc_core.enums import (
    ApprovalStatus,
    DeliveryStatus,
    DestinationType,
    NotificationType,
    RenditionStatus,
)
from padhoc_core.errors import (
    DestinationError,
    Forbidden,
    InvalidState,
    NotFound,
    ValidationFailed,
)
from padhoc_core.services import approval_rules, budgets, outbox
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import questions as questions_service
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import (
    Principal,
    feed_slug,
    parse_uuid,
    scoped_idempotency_key,
    workspace_policy,
)
from padhoc_core.storage import Storage
from padhoc_core.urls import drop_presigned

# Destinations Padhoc does not push to: a consumer pulls, the agent carries the file, or a
# platform fetches it from a feed.
NOT_PUSHED = (DestinationType.PULL, DestinationType.AGENT, DestinationType.FEED)


def _now() -> datetime:
    return datetime.now(UTC)


async def get_delivery(
    session: AsyncSession, workspace_id: uuid.UUID, delivery_id: str | uuid.UUID
) -> Delivery:
    delivery = await session.get(Delivery, parse_uuid(delivery_id, "delivery"))
    if delivery is None or delivery.workspace_id != workspace_id:
        raise NotFound("delivery not found", code="unknown_delivery")
    return delivery


async def get_approval(
    session: AsyncSession, workspace_id: uuid.UUID, approval_id: str | uuid.UUID
) -> Approval:
    approval = await session.get(Approval, parse_uuid(approval_id, "approval"))
    if approval is None or approval.workspace_id != workspace_id:
        raise NotFound("approval not found")
    return approval


async def approval_for_delivery(session: AsyncSession, delivery_id: uuid.UUID) -> Approval | None:
    result = await session.execute(
        select(Approval)
        .where(Approval.delivery_id == delivery_id)
        .order_by(Approval.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_deliveries(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    snapshot_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 50,
) -> list[Delivery]:
    query = select(Delivery).where(Delivery.workspace_id == workspace_id)
    if snapshot_id is not None:
        query = query.where(Delivery.snapshot_id == snapshot_id)
    if status:
        query = query.where(Delivery.status == status)
    result = await session.execute(
        query.order_by(Delivery.created_at.desc()).limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


async def list_approvals(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    status: str | None = ApprovalStatus.PENDING,
    limit: int = 50,
) -> list[Approval]:
    query = select(Approval).where(Approval.workspace_id == workspace_id)
    if status:
        query = query.where(Approval.status == status)
    result = await session.execute(
        query.order_by(Approval.created_at.desc()).limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


# --- request ----------------------------------------------------------------------------------


async def _open_request(
    session: AsyncSession,
    principal: Principal,
    snapshot: Snapshot,
    destination: Destination,
    list_name: str,
) -> Delivery | None:
    """The same caller's request for the same file, still rendering or waiting for approval.
    Asking again returns it: no second rendition, approval request or round of e-mail."""
    requester = (
        Delivery.requested_by_token_id == principal.token.id
        if principal.token is not None
        else Delivery.requested_by_user_id == (principal.user.id if principal.user else None)
    )
    found = await session.execute(
        select(Delivery)
        .where(
            Delivery.snapshot_id == snapshot.id,
            Delivery.destination_id == destination.id,
            Delivery.list_name == list_name,
            Delivery.status.in_([DeliveryStatus.RENDERING, DeliveryStatus.PENDING_APPROVAL]),
            requester,
        )
        .order_by(Delivery.created_at.desc())
        .limit(1)
    )
    return found.scalar_one_or_none()


async def _remote_check(
    keyring: WorkspaceKeyring | None, destination: Destination, principal: Principal
) -> dict[str, Any] | None:
    """The destination account's check (``remote_precheck``). A token learns only that it
    failed and why in a word (the code): the provider's answer can carry the account's own
    settings, and the people who manage the destination see it in full."""
    if keyring is None:
        return None
    try:
        return await destinations_service.remote_precheck(keyring, destination)
    except DestinationError as exc:
        if not principal.is_token:
            raise
        raise DestinationError(
            f"the account behind destination {destination.slug!r} did not pass its check "
            f"({exc.code}); ask an owner or admin to look at the destination",
            code=exc.code,
        ) from None


async def request_delivery(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    snapshot: Snapshot,
    destination: Destination,
    list_name: str,
    idempotency_key: str | None,
    keyring: WorkspaceKeyring | None = None,
    storage: Storage | None = None,
    rationale: str | None = None,
    questions: list[str] | None = None,
) -> tuple[Delivery, Approval | None]:
    """Create a delivery. Destinations with their own format start a rendition and get their
    approval request once it is sealed; the rest get it now (or are auto-approved).
    ``rationale`` and ``questions`` (ids or numbers) tell the approver why (ADR 0013).

    With ``keyring``, a Brevo or Resend account is checked with its stored key before anyone
    is asked to approve, and only once every check on the caller, the destination and the
    snapshot has passed."""
    principal.require_agent()
    idempotency_key = scoped_idempotency_key(principal, idempotency_key)
    if idempotency_key:
        existing = await session.execute(
            select(Delivery).where(
                Delivery.workspace_id == workspace.id, Delivery.idempotency_key == idempotency_key
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return found, await approval_for_delivery(session, found.id)
    if not principal.allowed_purpose(snapshot.purpose):
        raise Forbidden(
            f"this token may not deliver purpose {snapshot.purpose!r}", code="purpose_not_allowed"
        )
    if not principal.allowed_destination(destination.id):
        raise Forbidden(
            f"this token may not deliver to {destination.slug!r}", code="destination_not_allowed"
        )
    cap = principal.max_delivery_rows
    if cap is not None and (snapshot.row_count or 0) > cap:
        raise Forbidden(
            f"this token may deliver at most {cap:,} rows; the snapshot has more",
            code="row_cap_exceeded",
        )
    snapshots_service.require_deliverable(snapshot)
    destinations_service.check_compatibility(destination, snapshot)
    list_name = list_name.strip()
    if not list_name or len(list_name) > 120:
        raise ValidationFailed("list_name must be 1-120 characters")
    if destination.type == DestinationType.FEED and not feed_slug(list_name):
        raise ValidationFailed(
            "a feed serves each list at <list name>.csv, so its name needs a letter or digit "
            "(a-z, 0-9)"
        )
    if snapshot.fingerprint is None:
        raise InvalidState("snapshot has no fingerprint", code="snapshot_not_sealed")
    rationale = (rationale or "").strip() or None
    if rationale is not None and len(rationale) > 4000:
        raise ValidationFailed("rationale must be at most 4000 characters")
    cited = await questions_service.cited_questions(
        session, workspace.id, principal, snapshot.source_id, list(questions or [])
    )
    open_one = await _open_request(session, principal, snapshot, destination, list_name)
    if open_one is not None:
        return open_one, await approval_for_delivery(session, open_one.id)
    await budgets.claim(
        session,
        principal,
        workspace_id=workspace.id,
        action="delivery.attempt",
        limit=workspace_policy(workspace, settings).rate_limit_deliveries_per_hour,
        object_type="snapshot",
        object_id=snapshot.id,
        details={"destination": destination.slug, "list_name": list_name},
    )
    remote_check = await _remote_check(keyring, destination, principal)

    recipe = destinations_service.recipe_for(destination, snapshot)
    delivery = Delivery(
        workspace_id=workspace.id,
        snapshot_id=snapshot.id,
        destination_id=destination.id,
        list_name=list_name,
        purpose=snapshot.purpose,
        rationale=rationale,
        questions=[str(question.id) for question in cited],
        status=DeliveryStatus.RENDERING if recipe else DeliveryStatus.PENDING_APPROVAL,
        requested_by_token_id=principal.token.id if principal.token else None,
        requested_by_user_id=principal.user.id if principal.user else None,
        idempotency_key=idempotency_key,
        result={"remote_check": remote_check} if remote_check else {},
    )
    session.add(delivery)
    await session.flush()
    rendition = (
        await renditions_service.start_rendition(
            session, delivery=delivery, destination=destination, snapshot=snapshot, recipe=recipe
        )
        if recipe
        else None
    )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="delivery.requested",
        object_type="delivery",
        object_id=delivery.id,
        details={
            "snapshot_id": str(snapshot.id),
            "snapshot_number": snapshot.number,
            "fingerprint": snapshot.fingerprint,
            "destination": destination.slug,
            "list_name": list_name,
            "rows": snapshot.row_count,
            "rendition_id": str(rendition.id) if rendition else None,
            "recipe": recipe.as_dict() if recipe else None,
        },
    )
    if rendition is not None:
        return delivery, None
    approval = await open_approval(
        session,
        settings,
        workspace,
        delivery=delivery,
        destination=destination,
        snapshot=snapshot,
        rendition=None,
        storage=storage,
    )
    return delivery, approval


async def open_approval(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    *,
    delivery: Delivery,
    destination: Destination,
    snapshot: Snapshot,
    rendition: Rendition | None,
    inherited_from: Approval | None = None,
    storage: Storage | None = None,
) -> Approval:
    """Ask a human about this delivery, bound to the rendition's fingerprint when there is one.

    An approval that came from a parent whose child only removes rows carries over; otherwise
    a rule on the destination may decide on this file; otherwise the approvers are notified,
    with the reason each rule did not hold. ``storage`` reads membership indexes for
    ``max_change``; without it that condition cannot hold.
    """
    fingerprint = rendition.fingerprint if rendition is not None else snapshot.fingerprint
    if not fingerprint:
        raise InvalidState("nothing sealed to approve", code="snapshot_not_sealed")
    approval = Approval(
        workspace_id=workspace.id,
        delivery_id=delivery.id,
        snapshot_id=snapshot.id,
        destination_id=destination.id,
        rendition_id=rendition.id if rendition is not None else None,
        fingerprint=fingerprint,
        status=ApprovalStatus.PENDING,
    )
    session.add(approval)
    await session.flush()
    delivery.status = DeliveryStatus.PENDING_APPROVAL
    # A disabled destination gets no approval without a person: it waits for one.
    automatic = destinations_service.usable(destination)

    if (
        automatic
        and inherited_from is not None
        and inherited_from.status
        in (
            ApprovalStatus.APPROVED,
            ApprovalStatus.SUPERSEDED,
        )
    ):
        approval.status = ApprovalStatus.APPROVED
        approval.auto = inherited_from.auto
        approval.inherited_from_id = inherited_from.id
        approval.decided_by_user_id = inherited_from.decided_by_user_id
        approval.decided_at = _now()
        approval.comment = f"inherited from approval {inherited_from.id} (child removes rows only)"
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=Actor.system("erasure"),
            action="approval.inherited",
            object_type="approval",
            object_id=approval.id,
            details={"from": str(inherited_from.id), "fingerprint": fingerprint},
        )
        await _start_delivery(session, delivery, destination)
        return approval

    decision = await approval_rules.decide(
        session,
        storage,
        destination=destination,
        delivery=delivery,
        snapshot=snapshot,
        rendition=rendition,
        k_anonymity=workspace_policy(workspace, settings).k_anonymity,
    )
    approval.rule_check = decision.check
    if automatic and decision.rule is not None:
        rule = decision.rule
        approval.status = ApprovalStatus.APPROVED
        approval.auto = True
        approval.decided_at = _now()
        approval.comment = f"approved by rule {rule.get('id')} v{rule.get('version', 1)}"
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=Actor.system("policy"),
            action="approval.auto_approved",
            object_type="approval",
            object_id=approval.id,
            details={
                "delivery_id": str(delivery.id),
                "rule": rule,
                "facts": decision.check.get("facts"),
                "fingerprint": fingerprint,
            },
        )
        await _start_delivery(session, delivery, destination)
        return approval

    rows = rendition.row_count if rendition is not None else snapshot.row_count
    shape = f", rendered as {(rendition.recipe or {}).get('name')}" if rendition else ""
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.APPROVAL_REQUESTED,
        title=f"Approval requested: snapshot #{snapshot.number}",
        body=f"Snapshot #{snapshot.number}, {rows or 0:,} rows, purpose {snapshot.purpose}, to {destination.name} ({destination.type}) as {delivery.list_name!r}{shape}."
        + (f" No rule holds: {why}." if (why := decision.first_failure) else ""),
        link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/approvals/{approval.id}",
        snapshot_id=snapshot.id,
        delivery_id=delivery.id,
        approval_id=approval.id,
    )
    return approval


async def _start_delivery(
    session: AsyncSession, delivery: Delivery, destination: Destination
) -> None:
    """After approval: pull and agent-carried deliveries become available; the rest are pushed
    by the worker."""
    if destination.type in NOT_PUSHED:
        delivery.status = DeliveryStatus.APPROVED
        if destination.type == DestinationType.FEED:
            await _replace_in_feed(session, delivery)
        return
    delivery.status = DeliveryStatus.QUEUED
    outbox.enqueue(
        session,
        jobs.DELIVER,
        queue=jobs.QUEUE_DELIVERIES,
        lock=f"delivery:{delivery.id}",
        delivery_id=str(delivery.id),
    )


async def _replace_in_feed(session: AsyncSession, delivery: Delivery) -> None:
    """A feed serves one file per list name. The newly approved one replaces the one before:
    that delivery counts as delivered if a platform fetched it, else it expires unseen."""
    result = await session.execute(
        select(Delivery).where(
            Delivery.destination_id == delivery.destination_id,
            Delivery.list_name == delivery.list_name,
            Delivery.status == DeliveryStatus.APPROVED,
            Delivery.id != delivery.id,
        )
    )
    for previous in result.scalars():
        fetched = int((previous.result or {}).get("fetches", 0))
        previous.result = {**(previous.result or {}), "replaced_by": str(delivery.id)}
        if fetched:
            previous.status = DeliveryStatus.DELIVERED
            previous.delivered_at = previous.delivered_at or _now()
        else:
            previous.status = DeliveryStatus.EXPIRED
            previous.error = "replaced in the feed before any fetch"
        audit.record(
            session,
            workspace_id=previous.workspace_id,
            actor=Actor.system("feed"),
            action="delivery.replaced_in_feed",
            object_type="delivery",
            object_id=previous.id,
            details={"by": str(delivery.id), "fetches": fetched, "status": previous.status},
        )


async def approved_fingerprint(
    session: AsyncSession, approval: Approval, snapshot: Snapshot
) -> str | None:
    """The fingerprint the approval must still match: the rendition's when it has one."""
    if approval.rendition_id is None:
        return snapshot.fingerprint
    rendition = await session.get(Rendition, approval.rendition_id)
    if rendition is None or rendition.status != RenditionStatus.SEALED:
        return None
    return rendition.fingerprint


# --- decide -----------------------------------------------------------------------------------


async def decide(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    *,
    approval: Approval,
    approve: bool,
    comment: str | None,
) -> tuple[Approval, Delivery]:
    principal.require_approver()
    assert principal.user is not None
    if approval.status != ApprovalStatus.PENDING:
        raise InvalidState(f"approval is already {approval.status}", code="approval_not_pending")
    delivery = await get_delivery(session, workspace.id, approval.delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, workspace.id, approval.snapshot_id)
    destination = await destinations_service.get_destination(
        session, workspace.id, approval.destination_id
    )

    if approve:
        snapshots_service.require_deliverable(snapshot)
        if await approved_fingerprint(session, approval, snapshot) != approval.fingerprint:
            approval.status = ApprovalStatus.EXPIRED
            raise InvalidState(
                "what would leave changed since this approval was requested",
                code="fingerprint_mismatch",
            )
        destinations_service.check_compatibility(destination, snapshot)
        approval.status = ApprovalStatus.APPROVED
        await _start_delivery(session, delivery, destination)
        action = "approval.approved"
    else:
        approval.status = ApprovalStatus.REJECTED
        delivery.status = DeliveryStatus.REJECTED
        action = "approval.rejected"
    approval.decided_by_user_id = principal.user.id
    approval.decided_at = _now()
    approval.comment = (comment or "").strip() or None
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action=action,
        object_type="approval",
        object_id=approval.id,
        details={
            "delivery_id": str(delivery.id),
            "snapshot_id": str(snapshot.id),
            "snapshot_number": snapshot.number,
            "fingerprint": approval.fingerprint,
            "rendition_id": str(approval.rendition_id) if approval.rendition_id else None,
            "destination": destination.slug,
            "list_name": delivery.list_name,
            "rows": snapshot.row_count,
            "comment": approval.comment,
        },
    )
    return approval, delivery


# --- worker-side transitions ------------------------------------------------------------------


async def mark_delivering(
    session: AsyncSession,
    delivery: Delivery,
    *,
    external_ref: str | None = None,
    result: dict[str, Any] | None = None,
) -> None:
    delivery.status = DeliveryStatus.DELIVERING
    if external_ref:
        delivery.external_ref = external_ref
    if result:
        delivery.result = {**(delivery.result or {}), **drop_presigned(result)}


async def mark_delivered(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    delivery: Delivery,
    *,
    result: dict[str, Any] | None,
    actor: Actor,
) -> None:
    if delivery.status == DeliveryStatus.DELIVERED:
        return
    delivery.status = DeliveryStatus.DELIVERED
    delivery.delivered_at = _now()
    # A platform's answer can echo the presigned file URL Padhoc handed it: not kept.
    result = drop_presigned(result) if result else result
    if result:
        delivery.result = {**(delivery.result or {}), **result}
    snapshot = await session.get(Snapshot, delivery.snapshot_id)
    destination = await session.get(Destination, delivery.destination_id)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="delivery.delivered",
        object_type="delivery",
        object_id=delivery.id,
        details={
            "snapshot_id": str(delivery.snapshot_id),
            "fingerprint": snapshot.fingerprint if snapshot else None,
            "destination": destination.slug if destination else None,
            "result": result or {},
        },
    )
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.DELIVERY_DELIVERED,
        title=f"Delivered: snapshot #{snapshot.number if snapshot else '?'} to {destination.name if destination else '?'}",
        body=f"{snapshot.row_count if snapshot else 0:,} rows left Padhoc for {destination.name if destination else '?'} as {delivery.list_name!r}.",
        link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/deliveries/{delivery.id}",
        snapshot_id=delivery.snapshot_id,
        delivery_id=delivery.id,
    )


async def mark_failed(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    delivery: Delivery,
    *,
    error: str,
    actor: Actor,
) -> None:
    delivery.status = DeliveryStatus.FAILED
    error = drop_presigned(error)  # an error body can quote the file URL
    delivery.error = error[:4000]
    snapshot = await session.get(Snapshot, delivery.snapshot_id)
    destination = await session.get(Destination, delivery.destination_id)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="delivery.failed",
        object_type="delivery",
        object_id=delivery.id,
        details={"error": error[:500], "destination": destination.slug if destination else None},
    )
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.DELIVERY_FAILED,
        title=f"Delivery failed: snapshot #{snapshot.number if snapshot else '?'} to {destination.name if destination else '?'}",
        body=f"The delivery to {destination.name if destination else '?'} failed: {error[:200]}",
        link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/deliveries/{delivery.id}",
        snapshot_id=delivery.snapshot_id,
        delivery_id=delivery.id,
    )
