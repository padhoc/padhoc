"""Agent SQL reaches catalog datasets and their exportable columns only, also from inside a
subquery: a UNION there skipped the exportable check."""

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


async def _preview(world: World, token: str, query: str) -> dict[str, Any]:
    arguments = {"source": "demo-club", "purpose": "marketing", "query": query}
    return await mcp_call(world, token, "preview_query", arguments)


async def test_a_union_in_a_subquery_is_rejected(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "nested union")
    result = await _preview(world, demo["agent"], NESTED_UNION)
    assert "UNION/INTERSECT/EXCEPT" in result.get("error", ""), result
