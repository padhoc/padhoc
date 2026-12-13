"""A feed serves each list at <slug of its name>.csv. A delivery could be named '**' or in a script
without a-z/0-9; once approved, the feed's lookup raised on it, and every older list of that feed
and every unknown name answered 422 instead of the file or 404. Such names are now refused when
the delivery is asked for, and one already approved is skipped."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from .conftest import World
from .flows import QUERY, _wait_sealed, demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db


async def _approved(world: World, ws: str, delivery: dict[str, Any]) -> None:
    await world.drain()
    base = f"/api/v1/workspaces/{ws}"
    pending = ok(await world.client.get(f"{base}/deliveries/{delivery['id']}"))
    ok(await world.client.post(f"{base}/approvals/{pending['approval']['id']}/approve", json={}))
    await world.drain()


async def test_a_list_name_without_an_address_cannot_break_the_feed(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "feed list names")
    ws, token = demo["ws"], demo["agent"]
    feed = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Feed", "slug": "names-feed", "type": "feed", "config": {}},
        )
    )
    address = feed["feed_address"].removeprefix("http://test")
    async with world.agent(token) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": QUERY, "purpose": "marketing"},
            ),
            202,
        )
        snapshot = await _wait_sealed(agent, world, ws, queued["id"])

    def deliver(name: str) -> dict[str, Any]:
        return {"snapshot_id": snapshot["id"], "destination": "names-feed", "list_name": name}

    for name in ("**", "-", "Еженедельно"):
        refused = await mcp_call(world, token, "deliver_snapshot", deliver(name))
        assert "validation_failed" in refused["error"] and "letter or digit" in refused["error"]

    gold = await mcp_call(world, token, "deliver_snapshot", deliver("Weekly gold"))
    await _approved(world, ws, gold)
    later = await mcp_call(world, token, "deliver_snapshot", deliver("Later list"))
    await _approved(world, ws, later)
    # A newer approved delivery whose name has no address, as one approved before the check.
    async with world.app.state.database.session() as session:
        await session.execute(
            text("UPDATE deliveries SET list_name = '**' WHERE id = :id"),
            {"id": uuid.UUID(later["id"])},
        )
        await session.commit()

    transport = httpx.ASGITransport(app=world.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as platform:
        served = await platform.get(f"{address}/weekly-gold.csv")
        assert served.status_code == 200 and served.headers["content-type"].startswith("text/csv")
        unknown = await platform.get(f"{address}/nope.csv")
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "unknown_feed_list"
