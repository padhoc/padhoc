"""Snapshot requests and agent-facing representations."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit, jobs
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import Snapshot, Source, Workspace
from padhoc_core.definitions import ListDefinition, leaving_columns, row_file
from padhoc_core.disclosure import Perturber
from padhoc_core.enums import SnapshotStatus
from padhoc_core.errors import InvalidState, NotFound, RowLimitExceeded, ValidationFailed
from padhoc_core.report import AGENT_VIEW, CELL_KEY
from padhoc_core.services import outbox, row_files
from padhoc_core.services import queries as queries_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import (
    Principal,
    WorkspacePolicy,
    next_snapshot_number,
    parse_uuid,
    scoped_idempotency_key,
)
from padhoc_core.sqlcheck import DIALECTS


async def get_snapshot(
    session: AsyncSession, workspace_id: uuid.UUID, snapshot_ref: str | uuid.UUID
) -> Snapshot:
    """Look a snapshot up by UUID or by its per-workspace number."""
    snapshot: Snapshot | None = None
    text = str(snapshot_ref).strip().lstrip("#")
    if text.isdigit():
        result = await session.execute(
            select(Snapshot).where(
                Snapshot.workspace_id == workspace_id, Snapshot.number == int(text)
            )
        )
        snapshot = result.scalar_one_or_none()
    else:
        snapshot = await session.get(Snapshot, parse_uuid(text, "snapshot"))
    if snapshot is None or snapshot.workspace_id != workspace_id:
        raise NotFound(f"snapshot {snapshot_ref!r} not found", code="unknown_snapshot")
    return snapshot


async def list_snapshots(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    source_id: uuid.UUID | None = None,
    status: str | None = None,
    purpose: str | None = None,
    limit: int = 50,
    before: datetime | None = None,
) -> list[Snapshot]:
    query = select(Snapshot).where(Snapshot.workspace_id == workspace_id)
    if source_id is not None:
        query = query.where(Snapshot.source_id == source_id)
    if status:
        query = query.where(Snapshot.status == status)
    if purpose:
        query = query.where(Snapshot.purpose == purpose)
    if before is not None:
        query = query.where(Snapshot.created_at < before)
    result = await session.execute(
        query.order_by(Snapshot.created_at.desc()).limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


async def create_snapshot(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    policy: WorkspacePolicy,
    keyring: WorkspaceKeyring,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    sql: str | None = None,
    definition: ListDefinition | dict[str, Any] | None = None,
    ttl_days: int | None,
    parent_ref: str | None,
    idempotency_key: str | None,
) -> Snapshot:
    """``sql`` or a structured ``definition`` (ADR 0013), exactly one."""
    idempotency_key = scoped_idempotency_key(principal, idempotency_key)
    if idempotency_key:
        existing = await session.execute(
            select(Snapshot).where(
                Snapshot.workspace_id == workspace.id, Snapshot.idempotency_key == idempotency_key
            )
        )
        found = existing.scalar_one_or_none()
        if found is not None:
            return found

    prepared = await queries_service.prepare(
        session,
        workspace,
        principal,
        source=source,
        purpose=purpose,
        sql=sql,
        definition=definition,
    )
    validated = prepared.validated

    ttl = ttl_days if ttl_days is not None else (source.default_ttl_days or policy.default_ttl_days)
    if ttl < 1 or ttl > policy.max_ttl_days:
        raise ValidationFailed(
            f"ttl_days must be between 1 and {policy.max_ttl_days}",
            details={"max_ttl_days": policy.max_ttl_days},
        )

    parent: Snapshot | None = None
    if parent_ref:
        parent = await get_snapshot(session, workspace.id, parent_ref)
        if parent.source_id != source.id:
            raise ValidationFailed("parent snapshot belongs to a different source")

    # Everything that needs no source is checked above; from here on the attempt counts.
    await queries_service.claim_attempt(
        session,
        principal,
        workspace_id=workspace.id,
        action="snapshot.attempt",
        limit=policy.rate_limit_snapshots_per_hour,
        source=source,
        details={"purpose": purpose, "parent_id": str(parent.id) if parent else None},
    )
    adapter = sources_service.adapter_for(keyring, source)
    perturber = Perturber.for_workspace(keyring)
    if prepared.rows is not None:  # a file of rows: counted per person (ADR 0016)
        counts = await asyncio.to_thread(
            row_files.count, adapter, validated.resolved, source, prepared.rows, perturber.salt
        )
        row_files.check_size(counts, perturber, source)
        total = counts.rows
    else:
        total, key = await asyncio.to_thread(
            queries_service.count_with_cell_key,
            adapter,
            validated.resolved,
            source.key_column,
            DIALECTS.get(source.type, "postgres"),
            perturber.salt,
        )
        published = perturber.count(total, key)  # the same number the preview showed
        if published > source.max_rows:  # decided as the preview decides it
            raise RowLimitExceeded(
                f"query returns about {published:,} rows; the source allows at most "
                f"{source.max_rows:,}",
                details={"rows": published, "max_rows": source.max_rows},
            )

    now = datetime.now(UTC)
    number = await next_snapshot_number(session, workspace.id)
    snapshot = Snapshot(
        workspace_id=workspace.id,
        number=number,
        source_id=source.id,
        catalog_version_id=prepared.catalog_version.id,
        purpose=purpose,
        parent_id=parent.id if parent else None,
        status=SnapshotStatus.QUEUED,
        query=prepared.query_text,
        definition=prepared.definition,
        description=prepared.description,
        resolved_query=validated.resolved,
        query_sha256=validated.sha256,
        asof=validated.asof,
        key_column=source.key_column,
        key_type=source.key_type,
        source_row_count=total,
        schema=row_files.schema(
            validated.output_columns, validated.sensitive_columns, prepared.rows
        ),
        warnings=list(validated.warnings),
        ttl_days=ttl,
        expires_at=now + timedelta(days=ttl),
        created_by_token_id=principal.token.id if principal.token else None,
        created_by_user_id=principal.user.id if principal.user else None,
        idempotency_key=idempotency_key,
    )
    session.add(snapshot)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="snapshot.create",
        object_type="snapshot",
        object_id=snapshot.id,
        details={
            "number": number,
            "source": source.slug,
            "purpose": purpose,
            "estimated_rows": total,
            "ttl_days": ttl,
            "parent_id": str(parent.id) if parent else None,
            "catalog_version": prepared.catalog_version.version,
        },
    )
    outbox.enqueue(
        session, jobs.EXPORT_SNAPSHOT, queue=jobs.QUEUE_EXPORTS, snapshot_id=str(snapshot.id)
    )
    return snapshot


async def mark_failed(session: AsyncSession, snapshot: Snapshot, error: str, actor: Actor) -> None:
    snapshot.status = SnapshotStatus.FAILED
    snapshot.failed_at = datetime.now(UTC)
    snapshot.error = error[:4000]
    audit.record(
        session,
        workspace_id=snapshot.workspace_id,
        actor=actor,
        action="snapshot.failed",
        object_type="snapshot",
        object_id=snapshot.id,
        details={"error": error[:500]},
    )


def is_active(snapshot: Snapshot, now: datetime | None = None) -> bool:
    """Sealed, not expired, data still present, not superseded by a child."""
    now = now or datetime.now(UTC)
    return (
        snapshot.status == SnapshotStatus.SEALED
        and snapshot.expires_at > now
        and snapshot.data_deleted_at is None
        and snapshot.superseded_by_id is None
    )


def require_deliverable(snapshot: Snapshot) -> None:
    if snapshot.status != SnapshotStatus.SEALED:
        raise InvalidState(f"snapshot is {snapshot.status}, not sealed", code="snapshot_not_sealed")
    if snapshot.expires_at <= datetime.now(UTC) or snapshot.data_deleted_at is not None:
        raise InvalidState("snapshot has expired", code="snapshot_expired")
    if snapshot.superseded_by_id is not None:
        raise InvalidState(
            "snapshot was superseded by a derived snapshot",
            code="snapshot_superseded",
            details={"superseded_by": str(snapshot.superseded_by_id)},
        )


LEGACY_WITHHELD = (
    "sealed before counts for agents were perturbed: its counts, distributions and differences "
    "are withheld; a person sees them in the console"
)
_PRIVATE_REPORT_KEYS = (AGENT_VIEW, CELL_KEY)


def cell_key(snapshot: Snapshot) -> int | None:
    """The sealed rows' cell key, which a child's diff is perturbed with. Never published."""
    value = (snapshot.report or {}).get(CELL_KEY)
    return int(value) if value is not None else None


def agent_rows(snapshot: Snapshot) -> dict[str, Any]:
    """The row counts a token sees: perturbed from the sealed agent view; withheld for a
    snapshot that is not sealed yet or was sealed before agent views existed."""
    view = (snapshot.report or {}).get(AGENT_VIEW)
    if view is None:
        return {"count": None, "source_rows": None, "invalid": None, "duplicates": None}
    rows = {k: v for k, v in (view.get("rows") or {}).items() if k != "invalid_reasons"}
    return rows


def agent_report(snapshot: Snapshot) -> dict[str, Any] | None:
    """The report a token sees (ADR 0013). Never the exact one."""
    report = snapshot.report or {}
    if not report:
        return None
    view = report.get(AGENT_VIEW)
    if view is not None:
        return dict(view)
    diff = report.get("diff")
    return {
        "rows": agent_rows(snapshot),
        "columns": report.get("columns", []),
        "warnings": [],
        "suppressed": report.get("suppressed", True),
        "withheld": LEGACY_WITHHELD,
        "distributions": {},
        "examples": report.get("examples", []),
        **(
            {
                "diff": {
                    "parent_id": diff.get("parent_id"),
                    "added": None,
                    "removed": None,
                    "unchanged": None,
                }
            }
            if diff
            else {}
        ),
    }


def report_diff(snapshot: Snapshot, *, for_agent: bool = False) -> dict[str, Any] | None:
    report = agent_report(snapshot) if for_agent else snapshot.report
    return (report or {}).get("diff")


def public_view(
    snapshot: Snapshot,
    *,
    source: Source | None = None,
    include_manifest: bool = False,
    for_agent: bool = False,
) -> dict[str, Any]:
    """What agents and approvers see. Counts, distributions, masked examples; never rows or URLs.

    ``for_agent`` (every token) swaps in the perturbed agent view: tokens never see an exact
    number. People in the console see the exact report, which the approval needs. Nobody sees a
    cell key."""
    report = {k: v for k, v in (snapshot.report or {}).items() if k not in _PRIVATE_REPORT_KEYS}
    data: dict[str, Any] = {
        "id": str(snapshot.id),
        "number": snapshot.number,
        "status": snapshot.status,
        "source": {
            "id": str(snapshot.source_id),
            "slug": source.slug if source else None,
            "name": source.name if source else None,
        },
        "purpose": snapshot.purpose,
        "parent_id": str(snapshot.parent_id) if snapshot.parent_id else None,
        "superseded_by_id": str(snapshot.superseded_by_id) if snapshot.superseded_by_id else None,
        "key": {"column": snapshot.key_column, "type": snapshot.key_type},
        "definition": snapshot.definition,
        "description": snapshot.description,
        "query": snapshot.query,
        "resolved_query": snapshot.resolved_query,
        "asof": snapshot.asof.isoformat(),
        "catalog_version_id": str(snapshot.catalog_version_id)
        if snapshot.catalog_version_id
        else None,
        "rows": {
            "count": snapshot.row_count,
            "source_rows": snapshot.source_row_count,
            "invalid": snapshot.invalid_count,
            "duplicates": snapshot.duplicate_count,
        },
        "columns": leaving_columns(snapshot.schema),
        **row_files.view(snapshot.schema),
        "fingerprint": snapshot.fingerprint,
        "report": report or None,
        "warnings": snapshot.warnings or [],
        "derivation": snapshot.derivation,
        "ttl_days": snapshot.ttl_days,
        "created_at": snapshot.created_at.isoformat(),
        "sealed_at": snapshot.sealed_at.isoformat() if snapshot.sealed_at else None,
        "expires_at": snapshot.expires_at.isoformat(),
        "data_deleted_at": snapshot.data_deleted_at.isoformat()
        if snapshot.data_deleted_at
        else None,
        "error": snapshot.error,
    }
    if for_agent:
        view = agent_report(snapshot)
        data["rows"] = agent_rows(snapshot)
        data["report"] = view
        if view is not None:
            data["warnings"] = list(view.get("warnings") or [])
        include_manifest = False  # the manifest carries the exact counts
    if include_manifest:
        data["manifest"] = snapshot.manifest or None
        data["signature"] = snapshot.signature or None
    return data


def summary_view(snapshot: Snapshot, *, for_agent: bool = False) -> dict[str, Any]:
    return {
        "id": str(snapshot.id),
        "number": snapshot.number,
        "status": snapshot.status,
        "source_id": str(snapshot.source_id),
        "purpose": snapshot.purpose,
        "parent_id": str(snapshot.parent_id) if snapshot.parent_id else None,
        "row_count": agent_rows(snapshot)["count"] if for_agent else snapshot.row_count,
        "fingerprint": snapshot.fingerprint,
        "created_at": snapshot.created_at.isoformat(),
        "sealed_at": snapshot.sealed_at.isoformat() if snapshot.sealed_at else None,
        "expires_at": snapshot.expires_at.isoformat(),
        "key_type": snapshot.key_type,
        "derivation": snapshot.derivation,
        "superseded_by_id": str(snapshot.superseded_by_id) if snapshot.superseded_by_id else None,
        "per": "row" if row_file(snapshot.schema) else "person",
    }
