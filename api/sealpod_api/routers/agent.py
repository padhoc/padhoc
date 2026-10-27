"""Agent-facing operations: preview, snapshots, destinations, deliveries. The MCP server calls
the same service functions, so the two interfaces cannot drift."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query

from sealpod_api.deps import IdempotencyDep, SessionDep, WorkspaceDep
from sealpod_api.schemas import DeliveryCreate, PreviewRequest, SnapshotCreate
from sealpod_core.db.models import Destination, Source
from sealpod_core.enums import DestinationType
from sealpod_core.errors import Forbidden, NotFound
from sealpod_core.services import deliveries as deliveries_service
from sealpod_core.services import destinations as destinations_service
from sealpod_core.services import queries as queries_service
from sealpod_core.services import snapshots as snapshots_service
from sealpod_core.services import sources as sources_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["agent"])


@router.post("/preview")
async def preview_query(
    body: PreviewRequest, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    source = await sources_service.get_source(session, ctx.workspace.id, body.source_id)
    return await queries_service.preview(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.policy,
        await ctx.keyring(),
        ctx.principal,
        source=source,
        purpose=body.purpose,
        sql=body.query,
    )


@router.post("/snapshots", status_code=202)
async def create_snapshot(
    body: SnapshotCreate, ctx: WorkspaceDep, session: SessionDep, idempotency_key: IdempotencyDep
) -> dict[str, Any]:
    source = await sources_service.get_source(session, ctx.workspace.id, body.source_id)
    snapshot = await snapshots_service.create_snapshot(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.policy,
        await ctx.keyring(),
        ctx.principal,
        source=source,
        purpose=body.purpose,
        sql=body.query,
        ttl_days=body.ttl_days,
        parent_ref=body.parent_id,
        idempotency_key=idempotency_key,
    )
    return snapshots_service.public_view(snapshot, source=source)


@router.get("/snapshots")
async def list_snapshots(
    ctx: WorkspaceDep,
    session: SessionDep,
    source_id: str | None = None,
    status: str | None = None,
    purpose: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    before: datetime | None = None,
) -> dict[str, Any]:
    ctx.principal.require_member()
    source_uuid: uuid.UUID | None = None
    if source_id:
        source_uuid = (await sources_service.get_source(session, ctx.workspace.id, source_id)).id
    items = await snapshots_service.list_snapshots(
        session,
        ctx.workspace.id,
        source_id=source_uuid,
        status=status,
        purpose=purpose,
        limit=limit,
        before=before,
    )
    items = [s for s in items if ctx.principal.allowed_source(s.source_id)]
    return {"items": [snapshots_service.summary_view(s) for s in items]}


@router.get("/snapshots/{snapshot_ref}")
async def get_snapshot(
    snapshot_ref: str, ctx: WorkspaceDep, session: SessionDep, include_manifest: bool = False
) -> dict[str, Any]:
    ctx.principal.require_member()
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, snapshot_ref)
    if not ctx.principal.allowed_source(snapshot.source_id):
        raise NotFound("snapshot not found", code="unknown_snapshot")
    source = await session.get(Source, snapshot.source_id)
    data = snapshots_service.public_view(
        snapshot, source=source, include_manifest=include_manifest and ctx.principal.is_user
    )
    deliveries = await deliveries_service.list_deliveries(
        session, ctx.workspace.id, snapshot_id=snapshot.id, limit=20
    )
    destinations = {
        d.id: d for d in await destinations_service.list_destinations(session, ctx.workspace.id)
    }
    data["deliveries"] = [
        deliveries_service.delivery_view(
            d,
            approval=await deliveries_service.approval_for_delivery(session, d.id),
            destination=destinations.get(d.destination_id),
            snapshot=snapshot,
        )
        for d in deliveries
    ]
    children = await snapshots_service.list_snapshots(session, ctx.workspace.id, limit=20)
    data["children"] = [
        snapshots_service.summary_view(c) for c in children if c.parent_id == snapshot.id
    ]
    return data


@router.get("/destinations")
async def list_destinations(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    items = await destinations_service.list_destinations(
        session, ctx.workspace.id, enabled_only=ctx.principal.is_token
    )
    if ctx.principal.is_user and ctx.principal.role is not None and ctx.principal.role.can_manage:
        return {"items": [destinations_service.admin_view(d) for d in items]}
    return {"items": [destinations_service.public_view(d) for d in items]}


@router.post("/deliveries", status_code=202)
async def deliver_snapshot(
    body: DeliveryCreate, ctx: WorkspaceDep, session: SessionDep, idempotency_key: IdempotencyDep
) -> dict[str, Any]:
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, body.snapshot_id)
    if not ctx.principal.allowed_source(snapshot.source_id):
        raise NotFound("snapshot not found", code="unknown_snapshot")
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, body.destination
    )
    remote_check = await _remote_precheck(ctx, session, destination)
    delivery, approval = await deliveries_service.request_delivery(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        snapshot=snapshot,
        destination=destination,
        list_name=body.list_name,
        idempotency_key=idempotency_key,
        remote_check=remote_check,
    )
    return deliveries_service.delivery_view(
        delivery, approval=approval, destination=destination, snapshot=snapshot
    )


async def _remote_precheck(
    ctx: WorkspaceDep, session: SessionDep, destination: Destination
) -> dict[str, Any] | None:
    """Check the destination account before anyone is asked to approve (Brevo attributes, Resend audience)."""
    if destination.type not in (DestinationType.BREVO, DestinationType.RESEND):
        return None
    credentials = destinations_service.decrypt_credentials(await ctx.keyring(), destination)
    if destination.type == DestinationType.BREVO:
        from sealpod_core.destinations import brevo

        mapping = dict(destination.attribute_mapping or {})
        if not mapping:
            return {"ok": True, "attributes_checked": []}
        return await asyncio.to_thread(
            brevo.check_mapping,
            str(destination.config.get("api_base", "https://api.brevo.com/v3")),
            str(credentials["api_key"]),
            mapping,
        )
    from sealpod_core.destinations import resend

    return await asyncio.to_thread(
        resend.check_audience,
        str(destination.config.get("api_base", "https://api.resend.com")),
        str(credentials["api_key"]),
        str(destination.config["audience_id"]),
    )


@router.get("/deliveries")
async def list_deliveries(
    ctx: WorkspaceDep,
    session: SessionDep,
    snapshot_id: str | None = None,
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    ctx.principal.require_member()
    snapshot_uuid = (
        (await snapshots_service.get_snapshot(session, ctx.workspace.id, snapshot_id)).id
        if snapshot_id
        else None
    )
    deliveries = await deliveries_service.list_deliveries(
        session, ctx.workspace.id, snapshot_id=snapshot_uuid, status=status, limit=limit
    )
    destinations = {
        d.id: d for d in await destinations_service.list_destinations(session, ctx.workspace.id)
    }
    items = []
    for delivery in deliveries:
        snapshot = await snapshots_service.get_snapshot(
            session, ctx.workspace.id, delivery.snapshot_id
        )
        if not ctx.principal.allowed_source(snapshot.source_id):
            continue
        items.append(
            deliveries_service.delivery_view(
                delivery,
                approval=await deliveries_service.approval_for_delivery(session, delivery.id),
                destination=destinations.get(delivery.destination_id),
                snapshot=snapshot,
            )
        )
    return {"items": items}


@router.get("/deliveries/{delivery_id}")
async def get_delivery(delivery_id: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    delivery = await deliveries_service.get_delivery(session, ctx.workspace.id, delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, delivery.snapshot_id)
    if not ctx.principal.allowed_source(snapshot.source_id):
        raise Forbidden("this token may not see this delivery")
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, delivery.destination_id
    )
    approval = await deliveries_service.approval_for_delivery(session, delivery.id)
    return deliveries_service.delivery_view(
        delivery, approval=approval, destination=destination, snapshot=snapshot
    )
