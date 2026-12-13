"""Agent SQL had no length cap on /preview, /snapshots and the MCP tools, and its validation ran
on the API's event loop: one member's long statement held up every other request. SQL is now
capped at 20,000 characters on every dispatcher and checked in a worker thread."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db


async def test_agent_sql_is_capped_on_every_dispatcher(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "query size")
    ws, token = demo["ws"], demo["agent"]
    base = f"/api/v1/workspaces/{ws}"
    outputs = ", ".join(f"email AS e{i}" for i in range(2500))
    long = f"SELECT email, {outputs} FROM marketing_contacts"
    assert len(long) > 20_000
    request = {"source_id": "demo-club", "purpose": "marketing", "query": long}

    for path in ("preview", "snapshots"):
        err(await world.client.post(f"{base}/{path}", json=request), 422, "invalid_request")
    for tool in ("preview_query", "create_snapshot"):
        refused = await mcp_call(
            world, token, tool, {"source": "demo-club", "purpose": "marketing", "query": long}
        )
        assert "at most 20,000 characters" in refused["error"], refused

    # Within the cap the statement is checked as before (in a worker thread).
    fits = f"SELECT email, {', '.join(['email'] * 2000)} FROM marketing_contacts"
    assert len(fits) <= 20_000
    rejected = await mcp_call(
        world,
        token,
        "preview_query",
        {"source": "demo-club", "purpose": "marketing", "query": fits},
    )
    assert "output columns must be unique" in rejected["error"]
    preview = ok(
        await world.client.post(
            f"{base}/preview",
            json={**request, "query": "SELECT email, first_name FROM marketing_contacts"},
        )
    )
    assert preview["report"] is not None
