"""Agent SQL reaches catalog datasets and their exportable columns only, also from inside a
subquery: a UNION there skipped the exportable check, and a CTE declared in one subquery made
the same name in another skip the catalog, so the read-only role read Postgres's own catalogs
and statistics."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, mcp_call

pytestmark = pytest.mark.db

NESTED_UNION = (
    "SELECT m.email, (SELECT a.internal_score FROM marketing_contacts a WHERE a.fan_id = m.fan_id "
    "UNION ALL SELECT b.internal_score FROM marketing_contacts b "
    "WHERE b.fan_id = m.fan_id AND 1 = 0) AS score FROM marketing_contacts m"
)
DECOY = (
    "(SELECT min(fan_id) FROM (WITH {name} AS (SELECT 1 AS fan_id) "
    "SELECT fan_id FROM {name}) z) AS decoy"
)
SHADOWED = [
    "SELECT email, (SELECT string_agg(nspname, ',' ORDER BY nspname) FROM pg_namespace) AS leak, "
    + DECOY.format(name="pg_namespace")
    + " FROM marketing_contacts",
    "SELECT email, (SELECT string_agg(relname || '=' || CAST(n_live_tup AS TEXT), ',') "
    "FROM pg_stat_all_tables WHERE schemaname = 'demo') AS leak, "
    + DECOY.format(name="pg_stat_all_tables")
    + " FROM marketing_contacts",
]


async def _preview(world: World, token: str, query: str) -> dict[str, Any]:
    arguments = {"source": "demo-club", "purpose": "marketing", "query": query}
    return await mcp_call(world, token, "preview_query", arguments)


async def test_a_union_in_a_subquery_is_rejected(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "nested union")
    result = await _preview(world, demo["agent"], NESTED_UNION)
    assert "UNION/INTERSECT/EXCEPT" in result.get("error", ""), result


async def test_a_cte_in_one_subquery_does_not_hide_a_table_in_another(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    reader = {**demo_connection, "user": "padhoc_reader", "password": "reader"}
    demo = await demo_workspace(world, reader, "cte shadow")
    for query in SHADOWED:
        result = await _preview(world, demo["agent"], query)
        assert "is not in the catalog" in result.get("error", ""), result
    # A CTE in scope still reads as the CTE.
    scoped = await _preview(
        world,
        demo["agent"],
        "WITH pg_namespace AS (SELECT email FROM marketing_contacts) SELECT email FROM pg_namespace",
    )
    assert scoped.get("estimated_rows"), scoped
