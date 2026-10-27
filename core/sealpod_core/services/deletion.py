"""Deletion requests (GDPR erasure): find a key in every membership index, derive children
without that row for active undelivered snapshots, and log delivered ones."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sealpod.keys import KeyType, mask_key, normalize_key
from sealpod_core import audit, jobs
from sealpod_core.crypto import WorkspaceKeyring
from sealpod_core.db.models import DeletionRequest, Workspace
from sealpod_core.errors import NotFound, ValidationFailed
from sealpod_core.services import outbox
from sealpod_core.services.common import Principal, parse_uuid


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
