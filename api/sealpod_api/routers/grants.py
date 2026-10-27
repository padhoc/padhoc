"""Grants (service tokens) and destination callbacks."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request

from sealpod_api.deps import SessionDep, SettingsDep, StorageDep, WorkspaceDep
from sealpod_core.audit import Actor
from sealpod_core.crypto import hash_token
from sealpod_core.db.models import Delivery, Workspace
from sealpod_core.enums import DeliveryStatus
from sealpod_core.errors import NotFound
from sealpod_core.services import deliveries as deliveries_service
from sealpod_core.services import grants as grants_service
from sealpod_core.services import snapshots as snapshots_service

router = APIRouter(tags=["grants"])


@router.post("/workspaces/{workspace_id}/snapshots/{snapshot_ref}/grants")
async def request_grant(
    snapshot_ref: str, ctx: WorkspaceDep, session: SessionDep, storage: StorageDep
) -> dict[str, Any]:
    """Short-lived download URLs plus the signed manifest. Needs a service token whose
    destination has an approved delivery of this snapshot."""
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, snapshot_ref)
    return await grants_service.issue_grant(
        session, ctx.settings, storage, ctx.workspace, ctx.principal, snapshot=snapshot
    )


@router.post("/callbacks/brevo/{delivery_id}/{secret}")
async def brevo_callback(
    delivery_id: uuid.UUID,
    secret: str,
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Brevo's ``notifyUrl``: marks the delivery as delivered. Authenticated by the per-delivery secret."""
    delivery = await session.get(Delivery, delivery_id)
    if (
        delivery is None
        or not delivery.callback_secret_hash
        or delivery.callback_secret_hash != hash_token(secret)
    ):
        raise NotFound("unknown callback")
    try:
        payload = await request.json()
    except ValueError:
        payload = {}
    workspace = await session.get(Workspace, delivery.workspace_id)
    assert workspace is not None
    if delivery.status == DeliveryStatus.DELIVERING:
        await deliveries_service.mark_delivered(
            session,
            settings,
            workspace,
            delivery,
            result={"callback": payload if isinstance(payload, dict) else {}},
            actor=Actor.system("brevo-callback"),
        )
    return {"ok": True}
