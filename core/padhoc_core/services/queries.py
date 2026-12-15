"""Validate a list against a source's published catalog, and run previews.

A list arrives as a structured definition (ADR 0013), which Padhoc compiles to SQL, or as SQL
an agent wrote, which only sources with ``agent_sql`` accept from tokens. Either way the
validator checks the SQL and the read-only role runs it. Previews perturb every count.

Either way a list holds only people with a key (ADR 0015): a count is perturbed by the record
keys of the people behind it, and someone without a key has none here.
"""

from __future__ import annotations

import asyncio
import functools
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.catalog.schema import Catalog
from padhoc_core.config import Settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import CatalogVersion, Source, SourceTemplate, Workspace
from padhoc_core.definitions import (
    Dialect,
    ListDefinition,
    RowFile,
    compile_list,
    compile_rows,
    describe_list,
    dump,
    parse_list,
    wrap_holdout,
)
from padhoc_core.definitions.sqltext import CELL_KEY_MODULUS
from padhoc_core.disclosure import Perturber
from padhoc_core.errors import (
    Forbidden,
    InvalidState,
    RowLimitExceeded,
    ValidationFailed,
)
from padhoc_core.report import ReportBuilder, column_policies, standard_warnings
from padhoc_core.rows import RowProcessor, sha256_digest
from padhoc_core.services import budgets, row_files
from padhoc_core.services import sources as sources_service
from padhoc_core.services import workspaces as workspaces_service
from padhoc_core.services.common import Principal, WorkspacePolicy
from padhoc_core.sqlcheck import DIALECTS, ValidatedQuery, validate_query

# Agent SQL is parsed and checked in full before anything runs: bound the work one request asks.
MAX_QUERY_CHARS = 20_000


@dataclass(slots=True)
class CatalogContext:
    catalog: Catalog
    catalog_version: CatalogVersion
    template: SourceTemplate
    dialect: str


@dataclass(slots=True)
class PreparedQuery:
    validated: ValidatedQuery
    catalog: Catalog
    catalog_version: CatalogVersion
    template: SourceTemplate
    query_text: str  # what the agent wrote, or the SQL Padhoc compiled from the definition
    definition: dict[str, Any] | None = None
    description: str | None = None
    rows: RowFile | None = None  # a file of rows (ADR 0016)


async def catalog_context(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
) -> CatalogContext:
    """Authorization and the published catalog. Raises on any problem."""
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
    return CatalogContext(
        catalog=Catalog.model_validate(version.catalog),
        catalog_version=version,
        template=template,
        dialect=DIALECTS.get(source.type, "postgres"),
    )


def require_agent_sql(source: Source, principal: Principal) -> None:
    """Tokens send SQL only where an admin allowed it; members in the console always may."""
    if principal.is_token and not source.agent_sql:
        raise Forbidden(
            f"source {source.slug!r} takes structured definitions, not SQL",
            code="agent_sql_disabled",
            details={
                "hint": "send 'definition' instead of 'query'; for logic a definition cannot "
                "express, propose_segment"
            },
        )


async def prepare(
    session: AsyncSession,
    workspace: Workspace,
    principal: Principal,
    *,
    source: Source,
    purpose: str,
    sql: str | None = None,
    definition: ListDefinition | dict[str, Any] | None = None,
    asof: datetime | None = None,
) -> PreparedQuery:
    """Authorization, catalog lookup, compilation and structural validation."""
    if (sql is None) == (definition is None):
        raise ValidationFailed("send exactly one of 'definition' and 'query'")
    context = await catalog_context(session, workspace, principal, source=source, purpose=purpose)
    asof = asof or datetime.now(UTC)
    if sql is not None:
        require_agent_sql(source, principal)
        if len(sql) > MAX_QUERY_CHARS:
            raise ValidationFailed(f"query must be at most {MAX_QUERY_CHARS:,} characters")
        validated = await _validate(context, source, purpose, sql, asof)
        validated.resolved = only_keyed(validated.resolved, source.key_column)
        return PreparedQuery(
            validated=validated,
            catalog=context.catalog,
            catalog_version=context.catalog_version,
            template=context.template,
            query_text=sql,
        )
    parsed = parse_list(definition)
    dialect = Dialect(context.dialect)
    compiled = (compile_rows if parsed.per == "row" else compile_list)(
        context.catalog, parsed, purpose=purpose, key_column=source.key_column, dialect=dialect
    )
    hidden = frozenset(compiled.rows.hidden) if compiled.rows else frozenset()
    validated = await _validate(context, source, purpose, compiled.sql, asof, hidden)
    if compiled.rows is not None:
        validated.warnings.extend(compiled.rows.warnings)
    stored = dump(parsed)
    if compiled.holdout:
        validated.resolved = wrap_holdout(
            validated.resolved,
            key_column=source.key_column,
            fraction=compiled.holdout,
            seed=compiled.holdout_seed,
            dialect=dialect,
        )
        stored["holdout_seed"] = compiled.holdout_seed  # pinned, so refreshes hold out the same
        if parsed.limit is not None:
            validated.warnings.append("the limit applies before the holdout")
    return PreparedQuery(
        validated=validated,
        catalog=context.catalog,
        catalog_version=context.catalog_version,
        template=context.template,
        query_text=compiled.sql,
        definition=stored,
        description=describe_list(context.catalog, parsed, dataset=compiled.dataset),
        rows=compiled.rows,
    )


async def _validate(
    context: CatalogContext,
    source: Source,
    purpose: str,
    sql: str,
    asof: datetime,
    hidden: frozenset[str] = frozenset(),
) -> ValidatedQuery:
    """``validate_query`` in a worker thread: parsing and checking a long statement is CPU
    work that would otherwise hold up every other request on the event loop. Only plain values
    cross into the thread, never the database session."""
    return await asyncio.to_thread(
        functools.partial(
            validate_query,
            sql,
            catalog=context.catalog,
            views_schema=context.template.views_schema,
            purpose=purpose,
            key_column=source.key_column,
            key_type=source.key_type,
            asof=asof,
            dialect=context.dialect,
            hidden_outputs=hidden,
        )
    )


def only_keyed(resolved: str, key_column: str) -> str:
    """Agent SQL without the rows that have no key. A definition's SQL leaves them out itself
    (``compile_list``); here it happens after validation, as the holdout does."""
    return f"SELECT * FROM ({resolved}) AS padhoc_keyed WHERE padhoc_keyed.{key_column} IS NOT NULL"


async def claim_attempt(
    session: AsyncSession,
    principal: Principal,
    *,
    workspace_id: uuid.UUID,
    action: str,
    limit: int,
    source: Source,
    details: dict[str, Any],
) -> None:
    """Record an attempt at work that reaches the source (``budgets.claim``), right before the
    source is asked: an attempt that fails afterwards (a statement timeout, too many rows)
    still counts and stays in the audit log."""
    await budgets.claim(
        session,
        principal,
        workspace_id=workspace_id,
        action=action,
        limit=limit,
        object_type="source",
        object_id=source.id,
        details=details,
    )


def count_with_cell_key(
    adapter: Any, resolved: str, key_column: str, dialect: str, salt: str
) -> tuple[int, int]:
    """The exact row count and the sum of the rows' record keys, in one statement."""
    record = Dialect(dialect).record_key(f"padhoc_count.{key_column}", salt)
    sql = (
        f"SELECT COUNT(*) AS n, COALESCE(SUM({record}), 0) % {CELL_KEY_MODULUS} AS ck "
        f"FROM ({resolved}) AS padhoc_count"
    )
    _columns, rows = adapter.sample(sql, 1)
    if not rows:
        return 0, 0
    return int(rows[0][0] or 0), int(rows[0][1] or 0)


def _audit_details(
    purpose: str, sql: str | None, definition: ListDefinition | dict[str, Any] | None
) -> dict[str, Any]:
    details: dict[str, Any] = {"purpose": purpose}
    if sql is not None:
        details["query"] = sql[:4000]
    elif isinstance(definition, ListDefinition):
        details["definition"] = dump(definition)
    elif definition is not None:
        details["definition"] = definition
    return details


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
    sql: str | None = None,
    definition: ListDefinition | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate, count and sample. Nothing is stored except the audit event. Every count is
    perturbed (ADR 0013); below k the preview only says the list is smaller than k."""
    prepared = await prepare(
        session,
        workspace,
        principal,
        source=source,
        purpose=purpose,
        sql=sql,
        definition=definition,
    )
    validated = prepared.validated
    perturber = Perturber.for_workspace(keyring)
    # A query the validator refused never reached the source and does not count.
    await claim_attempt(
        session,
        principal,
        workspace_id=workspace.id,
        action="preview_query",
        limit=policy.rate_limit_previews_per_hour,
        source=source,
        details=_audit_details(purpose, sql, definition),
    )

    adapter = sources_service.adapter_for(keyring, source)
    if prepared.rows is not None:
        return await row_files.preview(
            settings, policy, perturber, adapter, source=source, purpose=purpose, prepared=prepared
        )
    total, cell_key = await asyncio.to_thread(
        count_with_cell_key,
        adapter,
        validated.resolved,
        source.key_column,
        DIALECTS.get(source.type, "postgres"),
        perturber.salt,
    )
    published_total = perturber.count(total, cell_key)
    # On the published count, like the k threshold: on the exact one, a set tuned to exactly
    # max_rows people would say for certain whether one more matched.
    if published_total > source.max_rows:
        raise RowLimitExceeded(
            f"query returns about {published_total:,} rows; "
            f"the source allows at most {source.max_rows:,}",
            details={"rows": published_total, "max_rows": source.max_rows},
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
        perturber=perturber,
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
    # Against the sample limit, decided on the published count: the exact one would say whether
    # the list holds exactly as many people as a preview samples, and the rows sampled would
    # tell how the noise moved a small list's count.
    based_on_sample = published_total > settings.preview_sample_rows
    # An empty list looks like a small one: both only say "fewer than k".
    withheld = not perturber.shown(total, cell_key, policy.k_anonymity)
    _valid, invalid, duplicates = report.published_counts(
        valid=processor.valid_rows,
        invalid=processor.invalid_rows,
        duplicates=processor.duplicate_rows,
    )
    warnings = list(validated.warnings)
    if not withheld:  # the standard warnings quote counts
        warnings += standard_warnings(
            total_rows=published_total,
            invalid_rows=invalid,
            duplicate_rows=duplicates,
            source_rows=published_total,
        )
    # One count for the list: the report says what estimated_rows says, so the same people are
    # never published twice with two different noises.
    built = report.build(
        total_rows=published_total,
        invalid_rows=invalid,
        duplicate_rows=duplicates,
        source_rows=published_total,
        warnings=warnings,
        based_on_sample=based_on_sample,
        withhold_counts=True,
        true_rows=total,
    )
    query = query_view(prepared, columns)
    return {
        "ok": True,
        "source": {"id": str(source.id), "slug": source.slug},
        "purpose": purpose,
        "catalog_version": prepared.catalog_version.version,
        "query": query,
        "estimated_rows": None if withheld else published_total,
        **({"estimated_rows_fewer_than": policy.k_anonymity} if withheld else {}),
        "max_rows": source.max_rows,
        "report": built,
    }


def query_view(prepared: PreparedQuery, columns: list[Any]) -> dict[str, Any]:
    """The query a preview ran, as the agent may see it: never a row."""
    validated = prepared.validated
    query: dict[str, Any] = {
        "resolved": validated.resolved,
        "datasets": validated.datasets,
        "segments": validated.segments_used,
        "columns": [{"name": c.name, "type": c.arrow_type, "db_type": c.db_type} for c in columns],
        "asof": validated.asof.isoformat(),
    }
    if prepared.definition is not None:
        query["definition"] = prepared.definition
        query["description"] = prepared.description
    if prepared.rows is not None:
        query["per"] = "row"
        query["kept_inside"] = list(prepared.rows.hidden)
    return query
