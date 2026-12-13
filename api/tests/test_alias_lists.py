"""Column alias lists rename columns by position: ``WITH c(x) AS (SELECT email …)``, ``(…) t(x)``
and ``FROM marketing_contacts m(a, b)``. The validator follows columns by name, so a rename
like that carried the key into a comparison with a chosen address (is this person in the
source?) and a first name into the examples under the name of an exportable column. Agent SQL
names its columns with AS instead, which the checks do follow."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest

from .conftest import World
from .flows import demo_workspace, err, mcp_call

pytestmark = pytest.mark.db

EXISTS = "SELECT email FROM marketing_contacts WHERE EXISTS (SELECT 1 FROM {source} WHERE {test})"
FILTERS = [
    "WITH c(x) AS (SELECT email FROM marketing_contacts) "
    + EXISTS.format(source="c", test="c.x = '{address}'"),
    EXISTS.format(source="(SELECT email FROM marketing_contacts) t(x)", test="t.x = '{address}'"),
]
OUTPUTS = [
    "WITH c(email, country, cc) AS (SELECT email, first_name, country FROM marketing_contacts) "
    "SELECT email, country FROM c",
    "SELECT email, country FROM (SELECT email, first_name, country FROM marketing_contacts) "
    "AS s(email, country, cc)",
    "SELECT m.email, m.country FROM marketing_contacts AS m(email, country)",
]


async def _preview(world: World, token: str, query: str) -> dict[str, Any]:
    arguments = {"source": "demo-club", "purpose": "marketing", "query": query}
    return await mcp_call(world, token, "preview_query", arguments)


async def test_alias_lists_are_rejected(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "alias lists")
    with psycopg.connect(**demo_connection) as conn:
        row = conn.execute("SELECT email FROM padhoc.marketing_contacts ORDER BY fan_id LIMIT 1")
        present = str(row.fetchone()[0])  # type: ignore[index]
        first_names = {
            str(r[0]) for r in conn.execute("SELECT first_name FROM padhoc.marketing_contacts")
        }

    for query in [f.format(address=present) for f in FILTERS] + OUTPUTS:
        result = await _preview(world, demo["agent"], query)
        assert "renames columns by position" in result.get("error", ""), (query, result)
        async with world.agent(demo["agent"]) as agent:
            body = err(
                await agent.post(
                    f"/api/v1/workspaces/{demo['ws']}/preview",
                    json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
                ),
                422,
                "query_rejected",
            )
        assert "column_alias_list" in {p["code"] for p in body["details"]["problems"]}

    # Named with AS, the same queries are followed: the comparison is refused, the first name
    # is hidden.
    named = "WITH c AS (SELECT email AS x FROM marketing_contacts) " + EXISTS.format(
        source="c", test=f"c.x = '{present}'"
    )
    assert (
        "cannot be compared with a value" in (await _preview(world, demo["agent"], named))["error"]
    )
    renamed = await _preview(
        world,
        demo["agent"],
        "WITH c AS (SELECT email, first_name AS country FROM marketing_contacts) "
        "SELECT email, country FROM c",
    )
    examples = renamed["report"]["examples"]
    assert examples and all(e["country"] not in first_names for e in examples)
