"""What agents, approvers and the console see of deliveries and approvals: statuses, shapes,
counts and fingerprints, never rows or URLs."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.db.models import (
    Approval,
    Delivery,
    Destination,
    Grant,
    Question,
    Rendition,
    Snapshot,
    Source,
)
from padhoc_core.enums import DestinationType, GrantKind
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import questions as questions_service
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services import snapshots as snapshots_service


def agent_rule_check(check: dict[str, Any] | None) -> dict[str, Any] | None:
    """A rule check as a token may see it: which rule approved and which conditions failed.
    The facts (the file's exact rows, who entered and left) and the failure messages, which
    quote them, are for people."""
    if not check:
        return None
    redacted: dict[str, Any] = {
        "results": [
            {
                "rule_id": result.get("rule_id"),
                "version": result.get("version"),
                "failed": [{"condition": f.get("condition")} for f in result.get("failed", [])],
            }
            for result in check.get("results", [])
        ]
    }
    if "approved_by" in check:
        redacted["approved_by"] = check["approved_by"]
    return redacted


def approval_view(approval: Approval, *, for_agent: bool = False) -> dict[str, Any]:
    rule_check = approval.rule_check or None
    return {
        "id": str(approval.id),
        "delivery_id": str(approval.delivery_id),
        "snapshot_id": str(approval.snapshot_id),
        "destination_id": str(approval.destination_id),
        "rendition_id": str(approval.rendition_id) if approval.rendition_id else None,
        "fingerprint": approval.fingerprint,
        "status": approval.status,
        "auto": approval.auto,
        "inherited_from_id": str(approval.inherited_from_id)
        if approval.inherited_from_id
        else None,
        "decided_by_user_id": str(approval.decided_by_user_id)
        if approval.decided_by_user_id
        else None,
        "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
        "comment": approval.comment,
        "rule_check": agent_rule_check(rule_check) if for_agent else rule_check,
        "created_at": approval.created_at.isoformat(),
    }


def delivery_view(
    delivery: Delivery,
    *,
    approval: Approval | None = None,
    destination: Destination | None = None,
    snapshot: Snapshot | None = None,
    rendition: Rendition | None = None,
    carry: dict[str, Any] | None = None,
    for_agent: bool = False,
) -> dict[str, Any]:
    """``for_agent`` (every token): counts derived from the file are replaced by the snapshot's
    perturbed count, or withheld (ADR 0013). People see them exact."""
    transport = None
    if destination is not None:
        transport = "agent" if destination.type == DestinationType.AGENT else "padhoc"
    return {
        "id": str(delivery.id),
        "snapshot_id": str(delivery.snapshot_id),
        "snapshot_number": snapshot.number if snapshot else None,
        "destination": {
            "id": str(delivery.destination_id),
            "slug": destination.slug if destination else None,
            "name": destination.name if destination else None,
            "type": destination.type if destination else None,
        },
        "transport": transport,
        "list_name": delivery.list_name,
        "purpose": delivery.purpose,
        "rationale": delivery.rationale,
        "questions": list(delivery.questions or []),
        "status": delivery.status,
        "approval": approval_view(approval, for_agent=for_agent) if approval else None,
        "rendition": renditions_service.rendition_view(
            rendition,
            for_agent=for_agent,
            agent_rows=snapshots_service.agent_rows(snapshot)["count"] if snapshot else None,
        )
        if rendition
        else None,
        "carry": carry,
        "result": {k: v for k, v in (delivery.result or {}).items() if k != "remote_check"},
        "error": delivery.error,
        "created_at": delivery.created_at.isoformat(),
        "delivered_at": delivery.delivered_at.isoformat() if delivery.delivered_at else None,
    }


async def carry_summary(session: AsyncSession, delivery: Delivery) -> dict[str, Any]:
    """Grants issued and redeemed for an agent-carried delivery, for the audit trail."""
    result = await session.execute(
        select(Grant)
        .where(Grant.delivery_id == delivery.id, Grant.kind == GrantKind.CARRY)
        .order_by(Grant.created_at)
    )
    grants = list(result.scalars())
    redeemed = [g for g in grants if g.redeemed_at is not None]
    confirmation = (delivery.result or {}).get("confirmation")
    return {
        "grants_issued": len(grants),
        "redeemed": bool(redeemed),
        "redeemed_at": redeemed[-1].redeemed_at.isoformat()
        if redeemed and redeemed[-1].redeemed_at
        else None,
        "confirmed": confirmation is not None,
    }


async def describe_delivery(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    delivery: Delivery,
    *,
    destination: Destination | None = None,
    snapshot: Snapshot | None = None,
    for_agent: bool = False,
) -> dict[str, Any]:
    destination = destination or await destinations_service.get_destination(
        session, workspace_id, delivery.destination_id
    )
    snapshot = snapshot or await snapshots_service.get_snapshot(
        session, workspace_id, delivery.snapshot_id
    )
    carry = (
        await carry_summary(session, delivery)
        if destination.type == DestinationType.AGENT
        else None
    )
    return delivery_view(
        delivery,
        approval=await deliveries_service.approval_for_delivery(session, delivery.id),
        destination=destination,
        snapshot=snapshot,
        rendition=await renditions_service.current_rendition(session, delivery.id),
        carry=carry,
        for_agent=for_agent,
    )


async def approval_detail(
    session: AsyncSession, workspace_id: uuid.UUID, approval: Approval
) -> dict[str, Any]:
    """Everything an approver needs: report, query, purpose, catalog version, destination, the
    rendition that would leave, and the diff with the parent. Exact: only people read it."""
    delivery = await deliveries_service.get_delivery(session, workspace_id, approval.delivery_id)
    snapshot = await snapshots_service.get_snapshot(session, workspace_id, approval.snapshot_id)
    destination = await destinations_service.get_destination(
        session, workspace_id, approval.destination_id
    )
    source = await session.get(Source, snapshot.source_id)
    parent = await session.get(Snapshot, snapshot.parent_id) if snapshot.parent_id else None
    rendition = (
        await session.get(Rendition, approval.rendition_id) if approval.rendition_id else None
    )
    questions = []
    for ref in delivery.questions or []:
        question = await session.get(Question, uuid.UUID(str(ref)))
        if question is not None:
            questions.append(questions_service.question_view(question, source=source))
    return {
        "questions": questions,
        "approval": approval_view(approval),
        "delivery": delivery_view(
            delivery,
            approval=approval,
            destination=destination,
            snapshot=snapshot,
            rendition=rendition,
        ),
        "snapshot": snapshots_service.public_view(snapshot, source=source),
        "parent": snapshots_service.summary_view(parent) if parent else None,
        "destination": destinations_service.public_view(destination),
        "rendition": renditions_service.rendition_view(rendition) if rendition else None,
    }
