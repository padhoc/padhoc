"""Admin-only configuration: destinations, notification channels, deletion requests."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from padhoc_api.deps import SessionDep, WorkspaceDep
from padhoc_api.schemas import (
    ChannelCreate,
    DeletionRequestCreate,
    DestinationCreate,
    DestinationUpdate,
)
from padhoc_core.enums import DestinationType
from padhoc_core.services import deletion as deletion_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import proposals as proposals_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["admin"])


@router.post("/destinations")
async def create_destination(
    body: DestinationCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    destination = await destinations_service.create_destination(
        session,
        ctx.workspace,
        await ctx.keyring(),
        name=body.name,
        slug=body.slug,
        dest_type=body.type,
        config=body.config,
        credentials=body.credentials,
        accepted_key_types=list(body.accepted_key_types) if body.accepted_key_types else None,
        attribute_mapping=body.attribute_mapping,
        auto_approve=body.auto_approve,
        actor=ctx.principal.actor(),
    )
    secret = (
        destinations_service.issue_feed_secret(session, destination, ctx.principal.actor())
        if destination.type == DestinationType.FEED
        else None
    )
    return destinations_service.admin_view(
        destination, base_url=ctx.settings.base_url, feed_secret=secret
    )


@router.post("/destinations/{destination_ref}/feed-secret")
async def rotate_feed_secret(
    destination_ref: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    """A new address for a feed; the old one stops working. The address is shown once."""
    ctx.principal.require_manage()
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, destination_ref
    )
    secret = destinations_service.issue_feed_secret(session, destination, ctx.principal.actor())
    return destinations_service.admin_view(
        destination, base_url=ctx.settings.base_url, feed_secret=secret
    )


@router.get("/destinations/{destination_ref}")
async def get_destination(
    destination_ref: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_member()
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, destination_ref
    )
    if ctx.principal.is_user and ctx.principal.role is not None and ctx.principal.role.can_manage:
        return destinations_service.admin_view(destination)
    return destinations_service.public_view(destination)


@router.post("/destinations/{destination_ref}/activate")
async def activate_destination(
    destination_ref: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    """Activate a destination an agent proposed. Until then nothing can be delivered there."""
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, destination_ref
    )
    await proposals_service.decide_proposal(session, destination, ctx.principal, activate=True)
    return destinations_service.admin_view(destination)


@router.post("/destinations/{destination_ref}/decline")
async def decline_destination(
    destination_ref: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, destination_ref
    )
    await proposals_service.decide_proposal(session, destination, ctx.principal, activate=False)
    return destinations_service.admin_view(destination)


@router.patch("/destinations/{destination_ref}")
async def update_destination(
    destination_ref: str, body: DestinationUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    destination = await destinations_service.get_destination(
        session, ctx.workspace.id, destination_ref
    )
    await destinations_service.update_destination(
        session,
        destination,
        await ctx.keyring(),
        name=body.name,
        config=body.config,
        credentials=body.credentials,
        accepted_key_types=list(body.accepted_key_types) if body.accepted_key_types else None,
        attribute_mapping=body.attribute_mapping,
        auto_approve=body.auto_approve,
        enabled=body.enabled,
        actor=ctx.principal.actor(),
    )
    return destinations_service.admin_view(destination)


@router.get("/channels")
async def list_channels(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    return {
        "items": [
            notifications_service.channel_view(c)
            for c in await notifications_service.list_channels(session, ctx.workspace.id)
        ]
    }


@router.post("/channels")
async def create_channel(
    body: ChannelCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    channel = await notifications_service.create_channel(
        session,
        ctx.workspace,
        await ctx.keyring(),
        channel_type=body.type,
        name=body.name,
        url=body.url,
        secret=body.secret,
        types=body.types,
        actor=ctx.principal.actor(),
    )
    return notifications_service.channel_view(channel)


@router.delete("/channels/{channel_id}")
async def delete_channel(
    channel_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    channel = await notifications_service.get_channel(session, ctx.workspace.id, channel_id)
    await notifications_service.delete_channel(session, channel, ctx.principal.actor())
    return {"ok": True}


@router.get("/deletion-requests")
async def list_deletion_requests(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    return {
        "items": [
            deletion_service.view(r)
            for r in await deletion_service.list_deletion_requests(session, ctx.workspace.id)
        ]
    }


@router.post("/deletion-requests", status_code=202)
async def create_deletion_request(
    body: DeletionRequestCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    request = await deletion_service.create_deletion_request(
        session,
        ctx.workspace,
        await ctx.keyring(),
        ctx.principal,
        key=body.key,
        key_type=body.key_type,
        default_country=body.default_country,
    )
    return deletion_service.view(request)


@router.get("/deletion-requests/{request_id}")
async def get_deletion_request(
    request_id: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    return deletion_service.view(
        await deletion_service.get_deletion_request(session, ctx.workspace.id, request_id)
    )
