"""Approvals: list, inspect, approve or reject. Humans only; tokens have no route here."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from padhoc_api.deps import SessionDep, WorkspaceDep
from padhoc_api.schemas import DecisionBody
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import delivery_views

router = APIRouter(prefix="/workspaces/{workspace_id}/approvals", tags=["approvals"])


@router.get("")
async def list_approvals(
    ctx: WorkspaceDep,
    session: SessionDep,
    status: str | None = "pending",
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    ctx.principal.require_member()
    if ctx.principal.is_token:
        from padhoc_core.errors import Forbidden

        raise Forbidden("approvals are for logged-in members")
    approvals = await deliveries_service.list_approvals(
        session, ctx.workspace.id, status=status or None, limit=limit
    )
    items = [
        await delivery_views.approval_detail(session, ctx.workspace.id, approval)
        for approval in approvals
    ]
    return {"items": items}


@router.get("/{approval_id}")
async def get_approval(approval_id: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    if ctx.principal.is_token:
        from padhoc_core.errors import Forbidden

        raise Forbidden("approvals are for logged-in members")
    approval = await deliveries_service.get_approval(session, ctx.workspace.id, approval_id)
    return await delivery_views.approval_detail(session, ctx.workspace.id, approval)


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: str, body: DecisionBody, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    approval = await deliveries_service.get_approval(session, ctx.workspace.id, approval_id)
    approval, delivery = await deliveries_service.decide(
        session, ctx.workspace, ctx.principal, approval=approval, approve=True, comment=body.comment
    )
    return {
        "approval": delivery_views.approval_view(approval),
        "delivery_status": delivery.status,
    }


@router.post("/{approval_id}/reject")
async def reject(
    approval_id: str, body: DecisionBody, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    approval = await deliveries_service.get_approval(session, ctx.workspace.id, approval_id)
    approval, delivery = await deliveries_service.decide(
        session,
        ctx.workspace,
        ctx.principal,
        approval=approval,
        approve=False,
        comment=body.comment,
    )
    return {
        "approval": delivery_views.approval_view(approval),
        "delivery_status": delivery.status,
    }
