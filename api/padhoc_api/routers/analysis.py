"""Questions and proposed segments (ADR 0013). The MCP tools ``analyze`` and ``propose_segment``
call the same service functions."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Query

from padhoc_api.deps import SessionDep, WorkspaceDep
from padhoc_api.schemas import ProposalDecision, QuestionCreate, SegmentProposalCreate
from padhoc_core.db.models import Source
from padhoc_core.errors import NotFound
from padhoc_core.services import questions as questions_service
from padhoc_core.services import segment_proposals as proposals_service
from padhoc_core.services import sources as sources_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["analysis"])


@router.post("/questions", status_code=201)
async def analyze(body: QuestionCreate, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    source = await sources_service.get_source(session, ctx.workspace.id, body.source_id)
    question = await questions_service.analyze(
        session,
        ctx.workspace,
        ctx.policy,
        await ctx.keyring(),
        ctx.principal,
        source=source,
        purpose=body.purpose,
        question=body.definition(),
    )
    return questions_service.question_view(question, source=source)


@router.get("/questions")
async def list_questions(
    ctx: WorkspaceDep,
    session: SessionDep,
    source_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    ctx.principal.require_member()
    source_uuid: uuid.UUID | None = None
    if source_id:
        source_uuid = (await sources_service.get_source(session, ctx.workspace.id, source_id)).id
    items = await questions_service.list_questions(
        session, ctx.workspace.id, source_id=source_uuid, limit=limit
    )
    return {
        "items": [
            questions_service.summary_view(q)
            for q in items
            if questions_service.visible(ctx.principal, q)
        ]
    }


@router.get("/questions/{question_ref}")
async def get_question(question_ref: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    question = await questions_service.get_question(session, ctx.workspace.id, question_ref)
    if not questions_service.visible(ctx.principal, question):
        raise NotFound("question not found", code="unknown_question")
    source = await session.get(Source, question.source_id)
    return questions_service.question_view(question, source=source)


@router.post("/segments/proposals", status_code=201)
async def propose_segment(
    body: SegmentProposalCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    source = await sources_service.get_source(session, ctx.workspace.id, body.source_id)
    proposal = await proposals_service.propose_segment(
        session,
        ctx.settings,
        ctx.workspace,
        ctx.principal,
        source=source,
        slug=body.slug,
        name=body.name,
        definition=body.definition,
        datasets=body.datasets,
        description=body.description,
        note=body.note,
    )
    return proposals_service.proposal_view(proposal)


@router.get("/segments/proposals")
async def list_segment_proposals(
    ctx: WorkspaceDep,
    session: SessionDep,
    template_id: uuid.UUID | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    ctx.principal.require_member()
    items = await proposals_service.list_proposals(
        session, ctx.workspace.id, template_id=template_id, status=status
    )
    return {"items": [proposals_service.proposal_view(p) for p in items]}


@router.post("/segments/proposals/{proposal_id}/accept")
async def accept_segment(
    proposal_id: str, body: ProposalDecision, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    proposal = await proposals_service.get_proposal(session, ctx.workspace.id, proposal_id)
    await proposals_service.decide(
        session, ctx.workspace, ctx.principal, proposal, accept=True, comment=body.comment
    )
    return proposals_service.proposal_view(proposal)


@router.post("/segments/proposals/{proposal_id}/decline")
async def decline_segment(
    proposal_id: str, body: ProposalDecision, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    proposal = await proposals_service.get_proposal(session, ctx.workspace.id, proposal_id)
    await proposals_service.decide(
        session, ctx.workspace, ctx.principal, proposal, accept=False, comment=body.comment
    )
    return proposals_service.proposal_view(proposal)
