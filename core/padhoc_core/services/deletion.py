"""Deletion requests (GDPR erasure): find a key in every membership index, derive children
without that row for active undelivered snapshots, and log delivered ones."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc.keys import KeyType, mask_key, normalize_key
from padhoc_core import audit, jobs
from padhoc_core.audit import Actor
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import (
    Approval,
    DeletionRequest,
    Delivery,
    Destination,
    Grant,
    Snapshot,
    Workspace,
)
from padhoc_core.enums import ApprovalStatus, DeliveryStatus, GrantKind, RenditionStatus
from padhoc_core.errors import NotFound, ValidationFailed
from padhoc_core.renditions import Recipe
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import outbox
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services.common import Principal, parse_uuid


async def create_deletion_request(
    session: AsyncSession,
    workspace: Workspace,
    keyring: WorkspaceKeyring,
    principal: Principal,
    *,
    key: str,
    key_type: str,
    default_country: str | None = None,
) -> DeletionRequest:
    principal.require_manage()
    normalized = normalize_key(key, KeyType(key_type), default_country=default_country)
    if not normalized.valid or normalized.value is None:
        raise ValidationFailed(f"key is not a valid {key_type}: {normalized.reason}")
    request = DeletionRequest(
        workspace_id=workspace.id,
        key_type=key_type,
        key_hmac=keyring.membership_hmac(normalized.value).hex(),
        masked_key=mask_key(normalized.value, key_type),
        status="queued",
        created_by_user_id=principal.user.id if principal.user else None,
    )
    session.add(request)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="deletion_request.created",
        object_type="deletion_request",
        object_id=request.id,
        details={"key_type": key_type, "masked_key": request.masked_key},
    )
    outbox.enqueue(
        session,
        jobs.PROCESS_DELETION_REQUEST,
        queue=jobs.QUEUE_MAINTENANCE,
        request_id=str(request.id),
    )
    return request


async def get_deletion_request(
    session: AsyncSession, workspace_id: uuid.UUID, request_id: str | uuid.UUID
) -> DeletionRequest:
    request = await session.get(DeletionRequest, parse_uuid(request_id, "deletion request"))
    if request is None or request.workspace_id != workspace_id:
        raise NotFound("deletion request not found")
    return request


async def list_deletion_requests(
    session: AsyncSession, workspace_id: uuid.UUID, limit: int = 50
) -> list[DeletionRequest]:
    result = await session.execute(
        select(DeletionRequest)
        .where(DeletionRequest.workspace_id == workspace_id)
        .order_by(DeletionRequest.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars())


def view(request: DeletionRequest) -> dict[str, Any]:
    return {
        "id": str(request.id),
        "key_type": request.key_type,
        "masked_key": request.masked_key,
        "status": request.status,
        "matches": request.matches,
        "error": request.error,
        "created_at": request.created_at.isoformat(),
        "completed_at": request.completed_at.isoformat() if request.completed_at else None,
    }


# Statuses in which a delivery has not left Padhoc yet and moves to an erasure child.
MOVABLE = (
    DeliveryStatus.RENDERING,
    DeliveryStatus.PENDING_APPROVAL,
    DeliveryStatus.APPROVED,
    DeliveryStatus.QUEUED,
)


def _now() -> datetime:
    return datetime.now(UTC)


async def move_to_child(
    session: AsyncSession, parent: Snapshot, child: Snapshot, actor: Actor
) -> list[Delivery]:
    """A system-made child that only removes rows inherits deliveries that have not left yet.

    A delivery without a rendition inherits its approval at once. A delivery with a rendition
    is rendered again from the child (the old rendition still holds the erased row); the new
    rendition inherits the approval when it is sealed, and unredeemed grants are revoked.
    """
    result = await session.execute(
        select(Delivery).where(Delivery.snapshot_id == parent.id, Delivery.status.in_(MOVABLE))
    )
    moved: list[Delivery] = []
    for delivery in result.scalars():
        delivery.snapshot_id = child.id
        approval = await deliveries_service.approval_for_delivery(session, delivery.id)
        rendition = await renditions_service.current_rendition(session, delivery.id)
        if rendition is not None:
            # A rendition still rendering from an earlier erasure carries the approval it was
            # to inherit: a second erasure before it sealed passes that on.
            inherit: str | None = None
            if rendition.status != RenditionStatus.SEALED:
                inherit = (rendition.context or {}).get("inherit_approval_id")
            rendition.status = RenditionStatus.SUPERSEDED
            if approval is not None and approval.status in (
                ApprovalStatus.APPROVED,
                ApprovalStatus.PENDING,
            ):
                if approval.status == ApprovalStatus.APPROVED:
                    inherit = str(approval.id)
                approval.status = ApprovalStatus.SUPERSEDED
            grants = await session.execute(
                select(Grant).where(
                    Grant.delivery_id == delivery.id,
                    Grant.kind == GrantKind.CARRY,
                    Grant.redeemed_at.is_(None),
                    Grant.revoked_at.is_(None),
                )
            )
            for grant in grants.scalars():
                grant.revoked_at = _now()
            destination = await session.get(Destination, delivery.destination_id)
            assert destination is not None
            delivery.status = DeliveryStatus.RENDERING
            await renditions_service.start_rendition(
                session,
                delivery=delivery,
                destination=destination,
                snapshot=child,
                recipe=Recipe.from_dict(rendition.recipe),
                context={"inherit_approval_id": inherit, "erasure_of": str(rendition.id)},
            )
        elif approval is not None:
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
                    decided_at=_now(),
                    comment=f"inherited from approval {approval.id} (child removes rows only)",
                )
                deliveries_service.copy_decider(approval, inherited)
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
            details={
                "from": str(parent.id),
                "to": str(child.id),
                "rerendered": rendition is not None,
            },
        )
    return moved
