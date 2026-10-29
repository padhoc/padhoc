"""Validate a query against a source's published catalog, and run previews."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.catalog.schema import Catalog
from padhoc_core.config import Settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import CatalogVersion, Source, SourceTemplate, Workspace
from padhoc_core.errors import Forbidden, InvalidState, RateLimited, RowLimitExceeded
from padhoc_core.report import ReportBuilder, column_policies, standard_warnings
from padhoc_core.rows import RowProcessor, sha256_digest
from padhoc_core.services import sources as sources_service
from padhoc_core.services import workspaces as workspaces_service
from padhoc_core.services.common import Principal, WorkspacePolicy
from padhoc_core.sqlcheck import DIALECTS, ValidatedQuery, validate_query


@dataclass(slots=True)
class PreparedQuery:
    validated: ValidatedQuery
    catalog: Catalog
    catalog_version: CatalogVersion
    template: SourceTemplate


async def prepare(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    sql: str,
    asof: datetime | None = None,
) -> PreparedQuery:
    """Authorization, catalog lookup and structural validation. Raises on any problem."""
    principal.require_agent()
    if not source.enabled:
        raise InvalidState("source is disabled", code="source_disabled")
    if not principal.allowed_source(source.id):
        raise Forbidden("this token may not use this source", code="source_not_allowed")
    if not principal.allowed_purpose(purpose):
        raise Forbidden(f"this token may not use purpose {purpose!r}", code="purpose_not_allowed")
    await workspaces_service.get_purpose(session, workspace.id, purpose)
    template = await sources_service.get_template(session, workspace.id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    if version is None:
        raise InvalidState("the source has no published catalog yet", code="no_catalog")
    catalog = Catalog.model_validate(version.catalog)
    validated = validate_query(
        sql,
        catalog=catalog,
        views_schema=template.views_schema,
        purpose=purpose,
        key_column=source.key_column,
        key_type=source.key_type,
        asof=asof or datetime.now(UTC),
        dialect=DIALECTS.get(source.type, "postgres"),
    )
    return PreparedQuery(
        validated=validated, catalog=catalog, catalog_version=version, template=template
    )


async def enforce_rate_limit(
    session: AsyncSession, principal: Principal, action: str, limit: int
) -> None:
    if principal.token is None:
        return
    count = await audit.count_recent_actions(
        session, actor_id=str(principal.token.id), action=action, window=timedelta(hours=1)
    )
    if count >= limit:
        raise RateLimited(
            f"rate limit reached: {limit} {action} per hour per token",
            details={"limit": limit, "window": "1h"},
        )


async def preview(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    policy: WorkspacePolicy,
    keyring: WorkspaceKeyring,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    sql: str,
) -> dict[str, Any]:
    """Validate, count and sample. Nothing is stored except the audit event."""
    await enforce_rate_limit(
        session, principal, "preview_query", policy.rate_limit_previews_per_hour
    )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="preview_query",
        object_type="source",
        object_id=source.id,
        details={"purpose": purpose, "query": sql[:4000]},
    )
    prepared = await prepare(session, workspace, principal, source=source, purpose=purpose, sql=sql)
    validated = prepared.validated

    adapter = sources_service.adapter_for(keyring, source)
    total = await asyncio.to_thread(adapter.count, validated.resolved)
    if total > source.max_rows:
        raise RowLimitExceeded(
            f"query returns {total} rows; the source allows at most {source.max_rows}",
            details={"rows": total, "max_rows": source.max_rows},
        )
    columns, rows = await asyncio.to_thread(
        adapter.sample, validated.resolved, settings.preview_sample_rows
    )
    names = [column.name for column in columns]
    report = ReportBuilder(
        columns=names,
        key_column=source.key_column,
        key_type=source.key_type,
        policies=column_policies(prepared.catalog, names, validated.sensitive_columns),
        k_anonymity=policy.k_anonymity,
    )
    processor = RowProcessor(
        columns=names,
        key_column=source.key_column,
        key_type=source.key_type,
        default_country=source.default_country,
        digest=sha256_digest,
        report=report,
    )
    for row in rows:
        processor.process(row)
    based_on_sample = total > len(rows)
    withheld = 0 < total < policy.k_anonymity
    warnings = list(validated.warnings)
    if not withheld:  # the standard warnings quote counts
        warnings += standard_warnings(
            total_rows=processor.valid_rows,
            invalid_rows=processor.invalid_rows,
            duplicate_rows=processor.duplicate_rows,
            source_rows=processor.source_rows,
        )
    built = report.build(
        total_rows=processor.valid_rows if not based_on_sample else total,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        source_rows=processor.source_rows,
        warnings=warnings,
        based_on_sample=based_on_sample,
        sample_rows=len(rows),
        withhold_counts=True,
    )
    return {
        "ok": True,
        "source": {"id": str(source.id), "slug": source.slug},
        "purpose": purpose,
        "catalog_version": prepared.catalog_version.version,
        "query": {
            "resolved": validated.resolved,
            "datasets": validated.datasets,
            "segments": validated.segments_used,
            "columns": [
                {"name": c.name, "type": c.arrow_type, "db_type": c.db_type} for c in columns
            ],
            "asof": validated.asof.isoformat(),
        },
        "estimated_rows": None if withheld else total,
        **({"estimated_rows_fewer_than": policy.k_anonymity} if withheld else {}),
        "max_rows": source.max_rows,
        "report": built,
    }
