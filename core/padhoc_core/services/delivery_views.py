"""What agents, approvers and the console see of deliveries and approvals: statuses, shapes,
counts and fingerprints, never rows or URLs."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.config import get_settings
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
from padhoc_core.enums import ApprovalStatus, DestinationType, GrantKind
from padhoc_core.services import approvals as approvals_service
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import questions as questions_service
from padhoc_core.services import renditions as renditions_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.urls import withhold_urls

# Counts of the file that a Padhoc-run transport reports (Brevo's ``rows``, Resend's
# ``created``) and Padhoc's own count of what an agent carried (``rows_sent``).
FILE_COUNTS = frozenset({"rows", "rows_sent", "created"})
# Numbers about the platform, not about people: how often a feed was fetched.
PLATFORM_NUMBERS = frozenset({"fetches"})


def agent_result(result: dict[str, Any] | None, agent_rows: int | None) -> dict[str, Any]:
    """``delivery.result`` as a token may see it (ADR 0013). A transport reports exact counts;
    a count of the file becomes the snapshot's perturbed count (``agent_rows``, ``None`` when
    the snapshot has no agent view), and any other number a platform returned (failures, its
    own statistics) is withheld. Identifiers, statuses and timestamps stay; any URL in them
    does not.

    The agent's own report in ``confirmation.counts`` (``confirm_delivery``) stays as it sent
    it: the agent carried that file and counted it itself (ADR 0009)."""
    shown: dict[str, Any] = {}
    for key, value in (result or {}).items():
        if key == "remote_check":
            continue
        if key == "confirmation" and isinstance(value, dict):
            counts = value.get("counts")
            shown[key] = {
                **_protect(value, agent_rows),
                "counts": dict(counts) if isinstance(counts, dict) else counts,
            }
            continue
        shown[key] = _protect_value(key, value, agent_rows)
    shown_without_urls: dict[str, Any] = withhold_urls(shown)
    return shown_without_urls


def _protect(values: dict[str, Any], agent_rows: int | None) -> dict[str, Any]:
    return {key: _protect_value(key, value, agent_rows) for key, value in values.items()}


def _protect_value(key: str, value: Any, agent_rows: int | None) -> Any:
    if isinstance(value, dict):
        return _protect(value, agent_rows)
    if isinstance(value, list):
        return [_protect_value(key, item, agent_rows) for item in value]
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    if key == "id" or key.endswith(("_id", "Id")) or key in PLATFORM_NUMBERS:
        return value
    return agent_rows if key in FILE_COUNTS else None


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


def decided_in(approval: Approval) -> str | None:
    """Where the decision was made: by a rule, in Padhoc's console or in a connected app."""
    if approval.status == ApprovalStatus.PENDING or approval.decided_at is None:
        return None
    if approval.auto:
        return "rule"
    return "app" if approval.decided_by_ref else "padhoc"


def approval_view(approval: Approval, *, for_agent: bool = False) -> dict[str, Any]:
    """``decided_by`` is somebody in a connected app, as that app named them (ADR 0017); a
    token does not read who, only that a person there decided."""
    rule_check = approval.rule_check or None
    in_app = approval.decided_by_ref is not None and not for_agent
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
        "decided_in": decided_in(approval),
        "decided_by": {
            "id": approval.decided_by_ref,
            "name": approval.decided_by_name,
            "app": approval.decided_via,
        }
        if in_app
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
    """``for_agent`` (every token): counts derived from the file, in the rendition and in what
    a transport reported, are replaced by the snapshot's perturbed count, or withheld
    (ADR 0013). People see them exact."""
    transport = None
    if destination is not None:
        transport = "agent" if destination.type == DestinationType.AGENT else "padhoc"
    agent_rows = snapshots_service.agent_rows(snapshot)["count"] if snapshot else None
    result = (
        agent_result(delivery.result, agent_rows)
        if for_agent
        else {k: v for k, v in (delivery.result or {}).items() if k != "remote_check"}
    )
    view: dict[str, Any] = {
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
            rendition, for_agent=for_agent, agent_rows=agent_rows
        )
        if rendition
        else None,
        "carry": carry,
        "result": result,
        "error": delivery.error,
        "created_at": delivery.created_at.isoformat(),
        "delivered_at": delivery.delivered_at.isoformat() if delivery.delivered_at else None,
    }
    if not for_agent:
        return view
    # A token never gets a URL: not in a platform's payload, an error text or a comment.
    withheld: dict[str, Any] = withhold_urls(view)
    return withheld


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
    approval = await deliveries_service.approval_for_delivery(session, delivery.id)
    view = delivery_view(
        delivery,
        approval=approval,
        destination=destination,
        snapshot=snapshot,
        rendition=await renditions_service.current_rendition(session, delivery.id),
        carry=carry,
        for_agent=for_agent,
    )
    # The one URL a token reads (every other is withheld above): the page where a logged-in
    # person decides. It approves nothing by itself, and an agent can hand it to that person.
    view["review_url"] = (
        approvals_service.review_url(get_settings(), workspace_id, approval.id)
        if approval is not None and approval.status == ApprovalStatus.PENDING
        else None
    )
    return view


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
