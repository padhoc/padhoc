"""Living lists (ADR 0011): saved definitions an agent refreshes. The MCP tools call the same
service functions."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from padhoc_api.deps import IdempotencyDep, SessionDep, WorkspaceDep
from padhoc_api.schemas import ListSave
from padhoc_core.errors import NotFound
from padhoc_core.services import living_lists as lists_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services import sources as sources_service

router = APIRouter(prefix="/workspaces/{workspace_id}/lists", tags=["lists"])


@router.post("")
async def save_list(body: ListSave, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    source = await sources_service.get_source(session, ctx.workspace.id, body.source_id)
    living = await lists_service.save_list(
        session,
        ctx.workspace,
        ctx.policy,
        ctx.principal,
        source=source,
        purpose=body.purpose,
        query=body.query,
        definition=body.definition,
        name=body.name,
        description=body.description,
        destination_ref=body.destination,
        ttl_days=body.ttl_days,
    )
    return await lists_service.describe_list(session, living, for_agent=ctx.principal.is_token)


@router.get("")
async def list_lists(
    ctx: WorkspaceDep, session: SessionDep, include_archived: bool = False
) -> dict[str, Any]:
    ctx.principal.require_agent()
    items = await lists_service.list_lists(
        session, ctx.workspace.id, include_archived=include_archived
    )
    return {
        "items": [
            lists_service.list_view(item)
            for item in items
            if ctx.principal.may_read(item.source_id, item.purpose)
        ]
    }


@router.get("/{list_ref}")
async def get_list(list_ref: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_agent()
    living = await _visible(session, ctx, list_ref)
    return await lists_service.describe_list(session, living, for_agent=ctx.principal.is_token)


@router.post("/{list_ref}/refresh", status_code=202)
async def refresh_list(
    list_ref: str, ctx: WorkspaceDep, session: SessionDep, idempotency_key: IdempotencyDep
) -> dict[str, Any]:
    living = await _visible(session, ctx, list_ref)
    snapshot = await lists_service.refresh_list(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.policy,
        await ctx.keyring(),
        ctx.principal,
        living=living,
        idempotency_key=idempotency_key,
    )
    return {
        **snapshots_service.public_view(snapshot, for_agent=ctx.principal.is_token),
        "list_id": str(living.id),
    }


@router.delete("/{list_ref}")
async def archive_list(list_ref: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    living = await _visible(session, ctx, list_ref)
    await lists_service.archive_list(session, ctx.workspace, ctx.principal, living)
    return lists_service.list_view(living)


async def _visible(session: SessionDep, ctx: WorkspaceDep, ref: str) -> Any:
    living = await lists_service.get_list(session, ctx.workspace.id, ref)
    if not ctx.principal.may_read(living.source_id, living.purpose):
        raise NotFound(f"list {ref!r} not found", code="unknown_list")
    return living
