"""Approval rules (ADR 0010): a rule decides on one sealed file, against facts about that file.

A rule never approves a definition, a series or a future file. It is checked once, when the
approval request for a sealed snapshot or rendition is created, and the approval binds to that
fingerprint exactly as a person's does. ``max_change`` measures against the last delivery a
*person* approved under the same list name to the same destination, so a series of small
automatic refreshes cannot drift away from what that person saw.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc.membership import MembershipIndex
from padhoc_core import renditions
from padhoc_core.config import Settings
from padhoc_core.db.models import (
    Approval,
    Delivery,
    Destination,
    Rendition,
    Snapshot,
    Workspace,
)
from padhoc_core.enums import ApprovalStatus, NotificationType
from padhoc_core.errors import ValidationFailed
from padhoc_core.services import notifications as notifications_service
from padhoc_core.storage import Storage, snapshot_prefix

DECIDED = (ApprovalStatus.APPROVED, ApprovalStatus.SUPERSEDED)


class AutoApproveRule(BaseModel):
    """All conditions must hold. ``purpose`` and ``max_rows`` are required."""

    model_config = ConfigDict(extra="forbid")
    id: str | None = Field(default=None, max_length=32)
    version: int = Field(default=1, ge=1)
    enabled: bool = True
    purpose: str
    max_rows: int = Field(ge=1)
    min_rows: int | None = Field(
        default=None, ge=1, description="Defaults to the workspace's k-threshold"
    )
    columns: list[str] | None = Field(
        default=None, description="Every snapshot column that leaves must be on this list"
    )
    max_change: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Keys entered plus left since the last delivery a person approved, as a "
        "fraction of that list's size",
    )
    max_per_day: int | None = Field(
        default=None, ge=1, description="Rule approvals to this destination in 24 hours"
    )


def normalize_rules(
    rules: list[dict[str, Any]] | None, previous: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Validate rules, give new ones an id and bump the version of changed ones."""
    try:
        parsed = [AutoApproveRule.model_validate(rule) for rule in rules or []]
    except ValidationError as exc:
        raise ValidationFailed(f"invalid auto_approve rule: {exc.errors()[0]['msg']}") from exc
    before = {str(rule.get("id")): rule for rule in previous or [] if rule.get("id")}
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for rule in parsed:
        data = rule.model_dump()
        old = before.get(str(data["id"])) if data["id"] else None
        if old is None:
            data["id"] = data["id"] if data["id"] and data["id"] not in seen else _new_id()
            data["version"] = 1
        else:
            same = _conditions(old) == _conditions(data)
            data["version"] = int(old.get("version", 1)) + (0 if same else 1)
        seen.add(data["id"])
        result.append(data)
    return result


def _new_id() -> str:
    return secrets.token_hex(4)


def _conditions(rule: dict[str, Any]) -> dict[str, Any]:
    clean = AutoApproveRule.model_validate({**rule, "id": None, "version": 1}).model_dump()
    return {key: value for key, value in clean.items() if key not in ("id", "version")}


def leaving_columns(snapshot: Snapshot, rendition: Rendition | None) -> list[str]:
    """Snapshot columns in the file that leaves: the recipe's sources when it renders."""
    columns = [str(c.get("name")) for c in (snapshot.schema or {}).get("columns", [])]
    if rendition is None:
        return columns
    recipe = rendition.recipe or {}
    if recipe.get("name") in (renditions.PLAIN_CSV, renditions.ROWS_CSV):
        return [str(source) for source, _target in recipe.get("params", {}).get("columns", [])]
    return [snapshot.key_column]


@dataclass(slots=True)
class RuleDecision:
    rule: dict[str, Any] | None
    check: dict[str, Any]

    @property
    def first_failure(self) -> str | None:
        for result in self.check.get("results", []):
            for failure in result.get("failed", []):
                return str(failure["message"])
        return None


async def decide(
    session: AsyncSession,
    storage: Storage | None,
    *,
    destination: Destination,
    delivery: Delivery,
    snapshot: Snapshot,
    rendition: Rendition | None,
    k_anonymity: int,
) -> RuleDecision:
    """Check every enabled rule against the facts of this file; the first that holds approves."""
    rules = [rule for rule in destination.auto_approve or [] if rule.get("enabled", True)]
    if not rules:
        return RuleDecision(rule=None, check={})
    rows = rendition.row_count if rendition is not None else snapshot.row_count
    facts: dict[str, Any] = {
        "rows": int(rows or 0),
        "columns": leaving_columns(snapshot, rendition),
        "purpose": snapshot.purpose,
    }
    people = (snapshot.report or {}).get("people")
    if (snapshot.report or {}).get("per") == "row" and isinstance(people, dict):
        # A file of rows (ADR 0016): k rows can be one person's, so k people are needed.
        facts["people"] = int(people.get("count") or 0) + int(people.get("unnamed_rows") or 0)
    if any(rule.get("max_change") is not None for rule in rules):
        facts["change"] = await _change(session, storage, delivery=delivery, snapshot=snapshot)
    if any(rule.get("max_per_day") is not None for rule in rules):
        facts["rule_approvals_24h"] = await _rule_approvals(session, destination)
    results = []
    approved: dict[str, Any] | None = None
    for rule in rules:
        failed = _failures(rule, facts, k_anonymity)
        results.append(
            {"rule_id": rule.get("id"), "version": rule.get("version", 1), "failed": failed}
        )
        if not failed and approved is None:
            approved = rule
    check = {"facts": facts, "results": results}
    if approved is not None:
        check["approved_by"] = {"rule_id": approved.get("id"), "version": approved.get("version")}
    return RuleDecision(rule=approved, check=check)


def _failures(rule: dict[str, Any], facts: dict[str, Any], k: int) -> list[dict[str, str]]:
    failed: list[dict[str, str]] = []

    def fail(condition: str, message: str) -> None:
        failed.append({"condition": condition, "message": message})

    rows = int(facts["rows"])
    if rule["purpose"] != facts["purpose"]:
        fail("purpose", f"the purpose is {facts['purpose']}; the rule is for {rule['purpose']}")
    if rows > int(rule["max_rows"]):
        fail("max_rows", f"{rows:,} rows; the rule allows at most {int(rule['max_rows']):,}")
    min_rows = int(rule.get("min_rows") or k)
    if rows < min_rows:
        fail("min_rows", f"{rows:,} rows; the rule needs at least {min_rows:,}")
    people = facts.get("people")
    if people is not None and int(people) < k:
        fail("min_people", f"the rows are of {int(people):,} people; a rule needs at least {k:,}")
    allowed = rule.get("columns")
    if allowed is not None:
        extra = [column for column in facts["columns"] if column not in allowed]
        if extra:
            fail("columns", f"columns {extra} are not on the rule's list")
    max_change = rule.get("max_change")
    if max_change is not None:
        change = facts.get("change") or {}
        if change.get("fraction") is None:
            fail("max_change", str(change.get("reason") or "the change could not be measured"))
        elif float(change["fraction"]) > float(max_change):
            fail(
                "max_change",
                f"{float(change['fraction']):.0%} changed since the delivery a person approved "
                f"on {str(change['approved_at'])[:10]}; the rule allows {float(max_change):.0%}",
            )
    max_per_day = rule.get("max_per_day")
    if max_per_day is not None:
        count = int(facts.get("rule_approvals_24h") or 0)
        if count >= int(max_per_day):
            fail(
                "max_per_day",
                f"{count} deliveries to this destination were approved by a rule in the past "
                f"24 hours; the rule allows {int(max_per_day)}",
            )
    return failed


async def last_person_approved(
    session: AsyncSession, *, destination_id: Any, list_name: str, exclude: Any = None
) -> tuple[Approval, Delivery] | None:
    """The newest delivery under ``list_name`` to this destination that a person approved."""
    query = (
        select(Approval, Delivery)
        .join(Delivery, Delivery.id == Approval.delivery_id)
        .where(
            Delivery.destination_id == destination_id,
            Delivery.list_name == list_name,
            Approval.status.in_([s.value for s in DECIDED]),
            Approval.auto.is_(False),
            # In the console, or in a connected app whose key passed it on (ADR 0017).
            or_(
                Approval.decided_by_user_id.is_not(None),
                Approval.decided_by_ref.is_not(None),
            ),
        )
        .order_by(Approval.decided_at.desc())
        .limit(1)
    )
    if exclude is not None:
        query = query.where(Delivery.id != exclude)
    row = (await session.execute(query)).first()
    return (row[0], row[1]) if row else None


async def _change(
    session: AsyncSession, storage: Storage | None, *, delivery: Delivery, snapshot: Snapshot
) -> dict[str, Any]:
    found = await last_person_approved(
        session,
        destination_id=delivery.destination_id,
        list_name=delivery.list_name,
        exclude=delivery.id,
    )
    if found is None:
        return {
            "fraction": None,
            "reason": f"no delivery to this destination under {delivery.list_name!r} was "
            "approved by a person yet",
        }
    approval, base_delivery = found
    base = await session.get(Snapshot, base_delivery.snapshot_id)
    # Two indexes of 32 bytes a person, parsed and compared entry by entry: in a thread, since a
    # delivery request (any agent token) runs this inside the API.
    measured = (
        await asyncio.to_thread(_measure, storage, _index_key(snapshot), _index_key(base))
        if base is not None
        else None
    )
    if measured is None or base is None:
        return {"fraction": None, "reason": "a membership index could not be read"}
    entered, left, size = measured
    fraction = (entered + left) / size if size else (1.0 if entered else 0.0)
    return {
        "fraction": round(fraction, 6),
        "entered": entered,
        "left": left,
        "measured_against": {
            "delivery_id": str(base_delivery.id),
            "snapshot_number": base.number,
            "rows": size,
        },
        "approved_at": (approval.decided_at or approval.created_at).isoformat(),
    }


def _index_key(snapshot: Snapshot) -> str | None:
    path = (snapshot.membership or {}).get("path")
    if not path:
        return None
    return snapshot_prefix(str(snapshot.workspace_id), str(snapshot.id)) + str(path)


def _read_index(storage: Storage, key: str | None) -> MembershipIndex | None:
    if key is None:
        return None
    try:
        return MembershipIndex.from_bytes(storage.get_bytes(key))
    except Exception:
        return None


def _measure(
    storage: Storage | None, current_key: str | None, previous_key: str | None
) -> tuple[int, int, int] | None:
    """People who entered and left since the previous index, and its size."""
    if storage is None:
        return None
    current = _read_index(storage, current_key)
    previous = _read_index(storage, previous_key)
    if current is None or previous is None:
        return None
    entered, left = current.diff(previous)
    return entered, left, len(previous)


async def _rule_approvals(session: AsyncSession, destination: Destination) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    result = await session.execute(
        select(func.count(Approval.id)).where(
            Approval.destination_id == destination.id,
            Approval.auto.is_(True),
            Approval.inherited_from_id.is_(None),
            Approval.status.in_([s.value for s in DECIDED]),
            Approval.decided_at >= since,
        )
    )
    return int(result.scalar_one())


DIGEST_LINES = 20


async def send_digest(
    session: AsyncSession, settings: Settings, *, until: datetime, hours: int = 24
) -> int:
    """One notification per workspace naming the deliveries rules approved in the window, so
    approvers see what went out without a message per delivery. Returns workspaces notified."""
    since = until - timedelta(hours=hours)
    result = await session.execute(
        select(Approval, Delivery, Snapshot, Destination)
        .join(Delivery, Delivery.id == Approval.delivery_id)
        .join(Snapshot, Snapshot.id == Approval.snapshot_id)
        .join(Destination, Destination.id == Approval.destination_id)
        .where(
            Approval.auto.is_(True),
            Approval.inherited_from_id.is_(None),
            Approval.decided_at >= since,
            Approval.decided_at < until,
        )
        .order_by(Approval.workspace_id, Approval.decided_at)
    )
    by_workspace: dict[Any, list[str]] = {}
    for approval, delivery, snapshot, destination in result.all():
        rule = (approval.rule_check or {}).get("approved_by") or {}
        by_workspace.setdefault(approval.workspace_id, []).append(
            f"#{snapshot.number} to {destination.name} as {delivery.list_name!r}, "
            f"{snapshot.row_count or 0:,} rows, rule {rule.get('rule_id')} v{rule.get('version')}"
        )
    for workspace_id, lines in by_workspace.items():
        workspace = await session.get(Workspace, workspace_id)
        if workspace is None or workspace.deleted_at is not None:
            continue
        shown = lines[:DIGEST_LINES]
        more = len(lines) - len(shown)
        await notifications_service.emit(
            session,
            workspace,
            type=NotificationType.RULE_APPROVALS_DIGEST,
            title=f"{len(lines)} deliveries approved by rule in the past {hours} hours",
            body="\n".join(shown) + (f"\n…and {more} more" if more else ""),
            link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/approvals?status=approved",
        )
    return len(by_workspace)
