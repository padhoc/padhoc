"""Deliveries and approvals.

A delivery is one snapshot to one destination under one list name. Every delivery waits for
a human unless an admin configured auto-approval for that destination and purpose, with a
row cap. The approval binds to the snapshot's fingerprint and the destination; a different
fingerprint or destination needs a new decision.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sealpod_core import audit, jobs
from sealpod_core.audit import Actor
from sealpod_core.config import Settings
from sealpod_core.db.models import Approval, Delivery, Destination, Snapshot, Source, Workspace
from sealpod_core.enums import ApprovalStatus, DeliveryStatus, DestinationType, NotificationType
from sealpod_core.errors import Forbidden, InvalidState, NotFound, ValidationFailed
from sealpod_core.services import destinations as destinations_service
from sealpod_core.services import notifications as notifications_service
from sealpod_core.services import outbox
from sealpod_core.services import snapshots as snapshots_service
from sealpod_core.services.common import Principal, parse_uuid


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
    remote_check: dict[str, Any] | None = None,
) -> tuple[Delivery, Approval]:
    """Create a delivery plus its approval request (or auto-approve when policy allows)."""
    principal.require_agent()
    if idempotency_key:
        existing = await session.execute(
            select(Delivery).where(
                Delivery.workspace_id == workspace.id, Delivery.idempotency_key == idempotency_key
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            approval = await approval_for_delivery(session, found.id)
            if approval is not None:
                return found, approval
    if not principal.allowed_purpose(snapshot.purpose):
        raise Forbidden(
            f"this token may not deliver purpose {snapshot.purpose!r}", code="purpose_not_allowed"
        )
    snapshots_service.require_deliverable(snapshot)
    destinations_service.check_compatibility(destination, snapshot)
    list_name = list_name.strip()
    if not list_name or len(list_name) > 120:
        raise ValidationFailed("list_name must be 1-120 characters")
    if snapshot.fingerprint is None:
        raise InvalidState("snapshot has no fingerprint", code="snapshot_not_sealed")

    delivery = Delivery(
        workspace_id=workspace.id,
        snapshot_id=snapshot.id,
        destination_id=destination.id,
        list_name=list_name,
        purpose=snapshot.purpose,
        status=DeliveryStatus.PENDING_APPROVAL,
        requested_by_token_id=principal.token.id if principal.token else None,
        requested_by_user_id=principal.user.id if principal.user else None,
        idempotency_key=idempotency_key,
        result={"remote_check": remote_check} if remote_check else {},
    )
    session.add(delivery)
    await session.flush()
    approval = Approval(
        workspace_id=workspace.id,
        delivery_id=delivery.id,
        snapshot_id=snapshot.id,
        destination_id=destination.id,
        fingerprint=snapshot.fingerprint,
        status=ApprovalStatus.PENDING,
    )
    session.add(approval)
    await session.flush()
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
        },
    )

    rule = destinations_service.auto_approve_rule(
        destination, snapshot.purpose, snapshot.row_count or 0
    )
    if rule is not None:
        approval.status = ApprovalStatus.APPROVED
        approval.auto = True
        approval.decided_at = _now()
        approval.comment = (
            f"auto-approved by policy: purpose {rule['purpose']} up to {rule['max_rows']} rows"
        )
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
                "fingerprint": snapshot.fingerprint,
            },
        )
        await _start_delivery(session, delivery, destination)
    else:
        await notifications_service.emit(
            session,
            workspace,
            type=NotificationType.APPROVAL_REQUESTED,
            title=f"Approval requested: snapshot #{snapshot.number}",
            body=f"Snapshot #{snapshot.number}, {snapshot.row_count or 0:,} rows, purpose {snapshot.purpose}, to {destination.name} ({destination.type}) as {list_name!r}.",
            link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/approvals/{approval.id}",
            snapshot_id=snapshot.id,
            delivery_id=delivery.id,
            approval_id=approval.id,
        )
    return delivery, approval


async def _start_delivery(
    session: AsyncSession, delivery: Delivery, destination: Destination
) -> None:
    """After approval: pull destinations simply become available; the rest are pushed by the worker."""
    if destination.type == DestinationType.PULL:
        delivery.status = DeliveryStatus.APPROVED
        return
    delivery.status = DeliveryStatus.QUEUED
    outbox.enqueue(
        session,
        jobs.DELIVER,
        queue=jobs.QUEUE_DELIVERIES,
        lock=f"delivery:{delivery.id}",
        delivery_id=str(delivery.id),
    )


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
        if snapshot.fingerprint != approval.fingerprint:
            approval.status = ApprovalStatus.EXPIRED
            raise InvalidState(
                "the snapshot's fingerprint changed since this approval was requested",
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
        delivery.result = {**(delivery.result or {}), **result}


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
        body=f"{snapshot.row_count if snapshot else 0:,} rows left Sealpod for {destination.name if destination else '?'} as {delivery.list_name!r}.",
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


async def move_to_child(
    session: AsyncSession, parent: Snapshot, child: Snapshot, actor: Actor
) -> list[Delivery]:
    """A system-made child that only removes rows inherits pending and approved deliveries."""
    result = await session.execute(
        select(Delivery).where(
            Delivery.snapshot_id == parent.id,
            Delivery.status.in_(
                [DeliveryStatus.PENDING_APPROVAL, DeliveryStatus.APPROVED, DeliveryStatus.QUEUED]
            ),
        )
    )
    moved: list[Delivery] = []
    for delivery in result.scalars():
        delivery.snapshot_id = child.id
        approval = await approval_for_delivery(session, delivery.id)
        if approval is not None:
            if approval.status == ApprovalStatus.APPROVED:
                inherited = Approval(
                    workspace_id=approval.workspace_id,
                    delivery_id=delivery.id,
                    snapshot_id=child.id,
                    destination_id=approval.destination_id,
                    fingerprint=child.fingerprint or "",
                    status=ApprovalStatus.APPROVED,
                    auto=approval.auto,
                    inherited_from_id=approval.id,
                    decided_by_user_id=approval.decided_by_user_id,
                    decided_at=_now(),
                    comment=f"inherited from approval {approval.id} (child removes rows only)",
                )
                approval.status = ApprovalStatus.SUPERSEDED
                session.add(inherited)
            else:
                approval.snapshot_id = child.id
                approval.fingerprint = child.fingerprint or ""
        moved.append(delivery)
        audit.record(
            session,
            workspace_id=parent.workspace_id,
            actor=actor,
            action="delivery.moved_to_child",
            object_type="delivery",
            object_id=delivery.id,
            details={"from": str(parent.id), "to": str(child.id)},
        )
    return moved


# --- views ------------------------------------------------------------------------------------


def delivery_view(
    delivery: Delivery,
    *,
    approval: Approval | None = None,
    destination: Destination | None = None,
    snapshot: Snapshot | None = None,
) -> dict[str, Any]:
    return {
        "id": str(delivery.id),
        "snapshot_id": str(delivery.snapshot_id),
        "snapshot_number": snapshot.number if snapshot else None,
        "destination": {
            "id": str(delivery.destination_id),
            "slug": destination.slug if destination else None,
            "name": destination.name if destination else None,
            "type": destination.type if destination else None,
        },
        "list_name": delivery.list_name,
        "purpose": delivery.purpose,
        "status": delivery.status,
        "approval": approval_view(approval) if approval else None,
        "result": {k: v for k, v in (delivery.result or {}).items() if k != "remote_check"},
        "error": delivery.error,
        "created_at": delivery.created_at.isoformat(),
        "delivered_at": delivery.delivered_at.isoformat() if delivery.delivered_at else None,
    }


def approval_view(approval: Approval) -> dict[str, Any]:
    return {
        "id": str(approval.id),
        "delivery_id": str(approval.delivery_id),
        "snapshot_id": str(approval.snapshot_id),
        "destination_id": str(approval.destination_id),
        "fingerprint": approval.fingerprint,
        "status": approval.status,
        "auto": approval.auto,
        "inherited_from_id": str(approval.inherited_from_id)
        if approval.inherited_from_id
        else None,
        "decided_by_user_id": str(approval.decided_by_user_id)
        if approval.decided_by_user_id
        else None,
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "comment": approval.comment,
        "created_at": approval.created_at.isoformat(),
    }


async def approval_detail(
    session: AsyncSession, workspace_id: uuid.UUID, approval: Approval
) -> dict[str, Any]:
    """Everything an approver needs: report, query, purpose, catalog version, destination, diff."""
    delivery = await get_delivery(session, workspace_id, approval.delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, workspace_id, approval.snapshot_id)
    destination = await destinations_service.get_destination(
        session, workspace_id, approval.destination_id
    )
    source = await session.get(Source, snapshot.source_id)
    parent = await session.get(Snapshot, snapshot.parent_id) if snapshot.parent_id else None
    return {
        "approval": approval_view(approval),
        "delivery": delivery_view(
            delivery, approval=approval, destination=destination, snapshot=snapshot
        ),
        "snapshot": snapshots_service.public_view(snapshot, source=source),
        "parent": snapshots_service.summary_view(parent) if parent else None,
        "destination": destinations_service.public_view(destination),
    }
