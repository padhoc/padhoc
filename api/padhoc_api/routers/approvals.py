"""Approvals: list, inspect, approve or reject. For logged-in members, and for the approval key
of an app whose people decide there (ADR 0017); no other token has a route here."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from padhoc_api.deps import ApprovalWorkspaceDep, SessionDep
from padhoc_api.schemas import DecisionBody
from padhoc_core.db.models import Approval
from padhoc_core.services import approvals as approvals_service
from padhoc_core.services import delivery_views

router = APIRouter(prefix="/workspaces/{workspace_id}/approvals", tags=["approvals"])


async def _detail(
    ctx: ApprovalWorkspaceDep, session: SessionDep, approval: Approval
) -> dict[str, Any]:
    detail = await delivery_views.approval_detail(session, ctx.workspace.id, approval)
    detail["review_url"] = approvals_service.review_url(ctx.settings, ctx.workspace.id, approval.id)
    rows = (detail["rendition"] or {}).get("rows", detail["snapshot"]["rows"]["count"])
    detail["over_row_cap"] = approvals_service.over_row_cap(ctx.principal, rows)
    return detail


@router.get("")
async def list_approvals(
    ctx: ApprovalWorkspaceDep,
    session: SessionDep,
    status: str | None = "pending",
    delivery_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    approvals = await approvals_service.list_approvals(
        session,
        ctx.workspace.id,
        ctx.principal,
        status=status or None,
        delivery_id=delivery_id,
        limit=limit,
    )
    return {"items": [await _detail(ctx, session, approval) for approval in approvals]}


@router.get("/{approval_id}")
async def get_approval(
    approval_id: str, ctx: ApprovalWorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    approval = await approvals_service.get_approval(
        session, ctx.workspace.id, ctx.principal, approval_id
    )
    return await _detail(ctx, session, approval)


async def _decide(
    approval_id: str,
    body: DecisionBody,
    ctx: ApprovalWorkspaceDep,
    session: SessionDep,
    *,
    approve: bool,
) -> dict[str, Any]:
    approval = await approvals_service.get_approval(
        session, ctx.workspace.id, ctx.principal, approval_id
    )
    approval, delivery = await approvals_service.decide(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        approval=approval,
        approve=approve,
        comment=body.comment,
        fingerprint=body.fingerprint,
        decided_by=approvals_service.DecidedBy(id=body.decided_by.id, name=body.decided_by.name)
        if body.decided_by
        else None,
    )
    return {
        "approval": delivery_views.approval_view(approval),
        "delivery_status": delivery.status,
    }


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: str, body: DecisionBody, ctx: ApprovalWorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    return await _decide(approval_id, body, ctx, session, approve=True)


@router.post("/{approval_id}/reject")
async def reject(
    approval_id: str, body: DecisionBody, ctx: ApprovalWorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    return await _decide(approval_id, body, ctx, session, approve=False)
