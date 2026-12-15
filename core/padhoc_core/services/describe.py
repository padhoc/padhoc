"""What an agent learns about a source: datasets, column roles, segments and examples. Never
rows. One function for the REST API and the MCP server."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.catalog.schema import Catalog
from padhoc_core.db.models import Source
from padhoc_core.errors import NotFound
from padhoc_core.services import sources as sources_service
from padhoc_core.services.common import Principal

HOW_TO_ASK = (
    "Describe what you want with a definition; Padhoc writes the SQL. Ask questions with "
    "analyze: measures (people, <dataset>:count, <column>:sum, <column>:avg) by up to three "
    "dimensions (a column, <column>:month and other grains, segment:<slug>), with 'where' "
    "conditions. Every number describes at least k people and is slightly perturbed. A "
    "question starts from a dataset with 'counts_people_by': the column that tells people "
    "apart. When that is not the key, people without a key are counted too, and a list from "
    "the same 'where' holds only those with a valid key. A dataset with 'counts_rows_by' has "
    "many rows per person (order lines): ask about it alone, <dataset>:count counts its rows, "
    "and a row that names no person counts as one person. Build a "
    "list with a definition of the same 'where' plus 'columns' (the key is added), and "
    "preview_query before create_snapshot. For a file with one row per row of a dataset with "
    '\'counts_rows_by\' (every order line of a month, for a partner), add "per": "row": only '
    "the listed 'columns' leave, and Padhoc keeps the key inside to record whose rows they are. "
    "Column roles say what each column may do: filter, "
    "group_by, measures. A condition is {field, <operator>}, {segment}, {has|has_no, where, "
    "within}, {any: [...]} or {not: {...}}; operators are eq, ne, in, not_in, gt, gte, lt, lte, "
    "between, is_null and within (30d, 12w, 6m, 1y up to :asof). When a definition cannot "
    "express what you need, propose_segment."
)
HOW_TO_SQL = (
    " This source also takes SQL in 'query': one SELECT over the datasets (no schema prefix), "
    "the key column in the output, only exportable columns selected, {{segment:slug}} for "
    "segments and :asof for the current time."
)


async def describe_source(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    principal: Principal,
    source: Source,
    *,
    as_agent: bool = False,
) -> dict[str, Any]:
    """``as_agent`` lets a person see what an agent token gets, SQL switch included."""
    template = await sources_service.get_template(session, workspace_id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    purposes = principal.token.scopes.get("purposes") if principal.token else None
    takes_sql = source.agent_sql or not (principal.is_token or as_agent)
    catalog = (
        Catalog.model_validate(version.catalog).describe(
            purposes=purposes or None,
            key_column=source.key_column,
            sql_examples=takes_sql,
        )
        if version
        else None
    )
    return {
        "source": {
            "id": str(source.id),
            "slug": source.slug,
            "name": source.name,
            "type": source.type,
            "query_language": "definition+sql" if takes_sql else "definition",
            "agent_sql": source.agent_sql,
        },
        "key": {
            "column": source.key_column,
            "type": source.key_type,
            "default_country": source.default_country,
        },
        "limits": {"max_rows": source.max_rows, "default_ttl_days": source.default_ttl_days},
        "catalog_version": version.version if version else None,
        "catalog": catalog,
        "how_to_query": HOW_TO_ASK + (HOW_TO_SQL if takes_sql else ""),
    }


async def describe_dataset(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    source: Source,
    dataset: str,
    *,
    principal: Principal,
) -> dict[str, Any]:
    """One dataset, if it is released for a purpose the caller may use: a token limited to
    'analysis' does not see a dataset released only for 'marketing', as in describe_source."""
    template = await sources_service.get_template(session, workspace_id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    if version is None:
        raise NotFound("the source has no published catalog", code="no_catalog")
    catalog = Catalog.model_validate(version.catalog)
    found = catalog.dataset(dataset)
    released = found is not None and any(principal.allowed_purpose(p) for p in found.purposes)
    described = (
        catalog.describe_dataset(dataset, key_column=source.key_column) if released else None
    )
    if described is None:
        raise NotFound(f"dataset {dataset!r} is not in the catalog", code="unknown_dataset")
    if not source.agent_sql:
        described["example_queries"] = []
    return {"source_id": str(source.id), "catalog_version": version.version, **described}
