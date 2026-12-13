"""The length caps on what an agent stores lived only in the REST request models. MCP
propose_segment and save_list took the same arguments as plain strings, so one token stored
a 300,000-character description that every listing then read back in full, other agents'
list_lists included. The services now hold the caps."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db

LONG = "x" * 300_000
DEFINITION = {"where": [{"field": "country", "in": ["NL", "BE"]}], "columns": ["tier"]}
PROPOSAL = {
    "source": "demo-club",
    "slug": "long_desc",
    "name": "Long description",
    "definition": "tier = 'gold'",
    "datasets": ["marketing_contacts"],
}
LIST = {
    "source": "demo-club",
    "purpose": "marketing",
    "name": "Long list",
    "definition": DEFINITION,
}


async def test_mcp_tools_keep_the_rest_length_caps(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "text bounds")
    token = demo["agent"]

    for arguments in (
        {**PROPOSAL, "description": LONG},
        {**PROPOSAL, "note": "n" * 1001},
        {**PROPOSAL, "definition": f"tier = '{'g' * 8000}'"},
        {**PROPOSAL, "datasets": ["marketing_contacts"] * 11},
    ):
        refused = await mcp_call(world, token, "propose_segment", arguments)
        assert "validation_failed" in refused["error"], refused
    refused = await mcp_call(world, token, "save_list", {**LIST, "description": LONG})
    assert "validation_failed" in refused["error"], refused

    # At the caps they are stored, and a listing reads back no more than that.
    proposal = await mcp_call(
        world, token, "propose_segment", {**PROPOSAL, "description": "d" * 2000}
    )
    assert "error" not in proposal, proposal
    saved = await mcp_call(world, token, "save_list", {**LIST, "description": "d" * 2000})
    assert "error" not in saved, saved
    async with world.agent(token) as client:
        lists = ok(await client.get(f"/api/v1/workspaces/{demo['ws']}/lists"))["items"]
    assert max(len(item.get("description") or "") for item in lists) == 2000
