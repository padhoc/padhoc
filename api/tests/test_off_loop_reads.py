"""Whole files read inside a request run in a thread. A feed fetch read and hashed the whole
approved list on the event loop, and a delivery request to a destination with a max_change rule
read, parsed and compared two membership indexes there: every other request on the instance
waited, on every fetch and every request."""

from __future__ import annotations

import threading
from typing import Any

import httpx
import pytest

from padhoc_core.storage import MemoryStorage

from .conftest import World
from .flows import QUERY, _wait_sealed, demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db

RULE = {"purpose": "marketing", "max_rows": 100_000, "columns": ["email", "tier"]}


def _record_reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    reads: list[tuple[str, int]] = []
    real = MemoryStorage.get_bytes

    def recording(self: MemoryStorage, key: str) -> bytes:
        reads.append((key, threading.get_ident()))
        return real(self, key)

    monkeypatch.setattr(MemoryStorage, "get_bytes", recording)
    return reads


async def _snapshot(world: World, ws: str, token: str, query: str = QUERY) -> dict[str, Any]:
    async with world.agent(token) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
            ),
            202,
        )
        return await _wait_sealed(agent, world, ws, queued["id"])


async def _approve(world: World, ws: str, delivery: dict[str, Any]) -> None:
    await world.drain()
    base = f"/api/v1/workspaces/{ws}"
    pending = ok(await world.client.get(f"{base}/deliveries/{delivery['id']}"))
    ok(await world.client.post(f"{base}/approvals/{pending['approval']['id']}/approve", json={}))
    await world.drain()


async def test_a_feed_fetch_reads_its_file_off_the_event_loop(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = await demo_workspace(world, demo_connection, "feed reads")
    ws, token = demo["ws"], demo["agent"]
    feed = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Feed", "slug": "reads-feed", "type": "feed", "config": {}},
        )
    )
    snapshot = await _snapshot(world, ws, token)
    delivery = await mcp_call(
        world,
        token,
        "deliver_snapshot",
        {"snapshot_id": snapshot["id"], "destination": "reads-feed", "list_name": "Weekly"},
    )
    await _approve(world, ws, delivery)

    reads = _record_reads(monkeypatch)
    transport = httpx.ASGITransport(app=world.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as platform:
        served = await platform.get(
            f"{feed['feed_address'].removeprefix('http://test')}/weekly.csv"
        )
    assert served.status_code == 200 and served.content
    assert reads, "the feed read its file"
    assert threading.get_ident() not in {thread for _key, thread in reads}


async def test_a_max_change_rule_compares_indexes_off_the_event_loop(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = await demo_workspace(world, demo_connection, "rule reads")
    ws, token = demo["ws"], demo["agent"]
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Ruled",
                "slug": "ruled-reads",
                "type": "pull",
                "config": {},
                "auto_approve": [{**RULE, "max_change": 0.5}],
            },
        )
    )
    query = "SELECT email, tier FROM marketing_contacts WHERE fan_id <= {}"

    async def deliver(snapshot: dict[str, Any]) -> dict[str, Any]:
        async with world.agent(token) as agent:
            return dict(
                ok(
                    await agent.post(
                        f"/api/v1/workspaces/{ws}/deliveries",
                        json={
                            "snapshot_id": snapshot["id"],
                            "destination": "ruled-reads",
                            "list_name": "weekly",
                        },
                    ),
                    202,
                )
            )

    first = await deliver(await _snapshot(world, ws, token, query.format(4000)))
    await _approve(world, ws, first)
    refresh = await _snapshot(world, ws, token, query.format(4100))

    reads = _record_reads(monkeypatch)
    delivered = await deliver(refresh)
    assert delivered["status"] == "approved", "the rule measured the change"
    assert reads, "the rule read both membership indexes"
    assert threading.get_ident() not in {thread for _key, thread in reads}
