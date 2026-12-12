"""Agent-facing operations: preview, snapshots, destinations, deliveries. The MCP server calls
the same service functions, so the two interfaces cannot drift."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query, Request

from padhoc_api.deps import IdempotencyDep, SessionDep, StorageDep, WorkspaceDep
from padhoc_api.schemas import (
    DeliveryConfirm,
    DeliveryCreate,
    DestinationProposal,
    GrantRedeem,
    PreviewRequest,
    SnapshotCreate,
)
from padhoc_core.db.models import Snapshot, Source
from padhoc_core.errors import Forbidden, NotFound
from padhoc_core.services import carry as carry_service
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import delivery_views
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import proposals as proposals_service
from padhoc_core.services import queries as queries_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services import sources as sources_service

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
        definition=body.definition,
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
        definition=body.definition,
        ttl_days=body.ttl_days,
        parent_ref=body.parent_id,
        idempotency_key=idempotency_key,
    )
    return snapshots_service.public_view(snapshot, source=source, for_agent=ctx.principal.is_token)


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
    items = [s for s in items if ctx.principal.may_read(s.source_id, s.purpose)]
    for_agent = ctx.principal.is_token
    return {"items": [snapshots_service.summary_view(s, for_agent=for_agent) for s in items]}


@router.get("/snapshots/{snapshot_ref}")
async def get_snapshot(
    snapshot_ref: str, ctx: WorkspaceDep, session: SessionDep, include_manifest: bool = False
) -> dict[str, Any]:
    ctx.principal.require_member()
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, snapshot_ref)
    if not ctx.principal.may_read(snapshot.source_id, snapshot.purpose):
        raise NotFound("snapshot not found", code="unknown_snapshot")
    source = await session.get(Source, snapshot.source_id)
    for_agent = ctx.principal.is_token
    data = snapshots_service.public_view(
        snapshot,
        source=source,
        include_manifest=include_manifest and ctx.principal.is_user,
        for_agent=for_agent,
    )
    deliveries = await deliveries_service.list_deliveries(
        session, ctx.workspace.id, snapshot_id=snapshot.id, limit=20
    )
    destinations = {
        d.id: d for d in await destinations_service.list_destinations(session, ctx.workspace.id)
    }
    data["deliveries"] = [
        await delivery_views.describe_delivery(
            session,
            ctx.workspace.id,
            d,
            destination=destinations.get(d.destination_id),
            snapshot=snapshot,
            for_agent=for_agent,
        )
        for d in deliveries
    ]
    children = await snapshots_service.list_snapshots(session, ctx.workspace.id, limit=20)
    parent = await session.get(Snapshot, snapshot.parent_id) if snapshot.parent_id else None
    data["parent"] = snapshots_service.summary_view(parent, for_agent=for_agent) if parent else None
    data["children"] = [
        snapshots_service.summary_view(c, for_agent=for_agent)
        for c in children
        if c.parent_id == snapshot.id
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
    body: DeliveryCreate,
    ctx: WorkspaceDep,
    session: SessionDep,
    storage: StorageDep,
    idempotency_key: IdempotencyDep,
) -> dict[str, Any]:
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, body.snapshot_id)
    if not ctx.principal.allowed_source(snapshot.source_id):
        raise NotFound("snapshot not found", code="unknown_snapshot")
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, body.destination
    )
    remote_check = await destinations_service.remote_precheck(await ctx.keyring(), destination)
    delivery, _approval = await deliveries_service.request_delivery(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        snapshot=snapshot,
        destination=destination,
        list_name=body.list_name,
        idempotency_key=idempotency_key,
        remote_check=remote_check,
        storage=storage,
        rationale=body.rationale,
        questions=body.questions,
    )
    await session.flush()
    return await delivery_views.describe_delivery(
        session,
        ctx.workspace.id,
        delivery,
        destination=destination,
        snapshot=snapshot,
        for_agent=ctx.principal.is_token,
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
        if not ctx.principal.may_read(snapshot.source_id, snapshot.purpose):
            continue
        items.append(
            await delivery_views.describe_delivery(
                session,
                ctx.workspace.id,
                delivery,
                destination=destinations.get(delivery.destination_id),
                snapshot=snapshot,
                for_agent=ctx.principal.is_token,
            )
        )
    return {"items": items}


@router.get("/deliveries/{delivery_id}")
async def get_delivery(delivery_id: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    delivery = await deliveries_service.get_delivery(session, ctx.workspace.id, delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, delivery.snapshot_id)
    if not ctx.principal.may_read(snapshot.source_id, snapshot.purpose):
        raise Forbidden("this token may not see this delivery")
    return await delivery_views.describe_delivery(
        session, ctx.workspace.id, delivery, snapshot=snapshot, for_agent=ctx.principal.is_token
    )


@router.post("/deliveries/{delivery_id}/grants")
async def request_delivery_grant(
    delivery_id: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    """A single-use grant for an approved, agent-carried delivery. Redeem it with the SDK."""
    delivery = await deliveries_service.get_delivery(session, ctx.workspace.id, delivery_id)
    await _visible(session, ctx, delivery.snapshot_id)
    return await carry_service.request_delivery_grant(
        session, ctx.settings, ctx.workspace, ctx.principal, delivery=delivery
    )


@router.post("/grants/redeem")
async def redeem_delivery_grant(
    body: GrantRedeem,
    request: Request,
    ctx: WorkspaceDep,
    session: SessionDep,
    storage: StorageDep,
) -> dict[str, Any]:
    """For the SDK in the agent's sandbox only: short-lived URLs plus the signed rendition
    manifest. There is deliberately no MCP tool for this."""
    return await carry_service.redeem_delivery_grant(
        session,
        ctx.settings,
        storage,
        ctx.workspace,
        ctx.principal,
        secret=body.grant,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/deliveries/{delivery_id}/confirm")
async def confirm_delivery(
    delivery_id: str, body: DeliveryConfirm, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    delivery = await deliveries_service.get_delivery(session, ctx.workspace.id, delivery_id)
    await _visible(session, ctx, delivery.snapshot_id)
    await carry_service.confirm_delivery(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        delivery=delivery,
        outcome=body.outcome,
        platform_ref=body.platform_ref,
        counts=body.counts,
        note=body.note,
    )
    return await delivery_views.describe_delivery(
        session, ctx.workspace.id, delivery, for_agent=ctx.principal.is_token
    )


@router.post("/destinations/proposals", status_code=201)
async def propose_destination(
    body: DestinationProposal, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    destination = await proposals_service.propose_destination(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        name=body.name,
        platform=body.platform,
        account=body.account,
        accepted_key_types=list(body.accepted_key_types) if body.accepted_key_types else None,
        attribute_mapping=body.attribute_mapping,
        recipe=body.recipe,
        note=body.note,
    )
    return destinations_service.public_view(destination)


async def _visible(session: SessionDep, ctx: WorkspaceDep, snapshot_id: uuid.UUID) -> None:
    snapshot = await snapshots_service.get_snapshot(session, ctx.workspace.id, snapshot_id)
    if not ctx.principal.may_read(snapshot.source_id, snapshot.purpose):
        raise NotFound("delivery not found", code="unknown_delivery")
