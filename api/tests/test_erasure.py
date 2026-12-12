"""Deletion requests reach every delivery that has not left Padhoc. Erasure was decided per
snapshot: one delivered sibling (a feed fetched once) exempted the whole snapshot, so its feed
kept serving the erased person."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, ok

pytestmark = pytest.mark.db

QUERY = "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 40"
FIRST, SECOND = "fan3@example.org", "fan4@example.org"  # both have consent: on the list


async def _approved(world: World, ws: str, token: str, snapshot_id: str) -> dict[str, Any]:
    async with world.agent(token) as agent:
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": snapshot_id,
                    "destination": "feed",
                    "list_name": "Weekly gold",
                },
            ),
            202,
        )
    await world.drain()
    pending = ok(await world.client.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
    approval = pending["approval"]["id"]
    ok(await world.client.post(f"/api/v1/workspaces/{ws}/approvals/{approval}/approve", json={}))
    await world.drain()
    return dict(pending)


async def _served(world: World, address: str) -> set[str]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as platform:
        response = await platform.get(address.removeprefix("http://test") + "/weekly-gold.csv")
    assert response.status_code == 200, response.text[:300]
    rows = list(csv.reader(io.StringIO(response.text)))
    column = rows[0].index("email")
    return {row[column].strip().lower() for row in rows[1:]}


async def _feed_with_snapshot(
    world: World, demo_connection: dict[str, Any], name: str
) -> tuple[str, str, str, dict[str, Any]]:
    demo = await demo_workspace(world, demo_connection, name)
    ws = demo["ws"]
    feed = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Feed", "slug": "feed", "type": "feed", "config": {}},
        )
    )
    async with world.agent(demo["agent"]) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": QUERY, "purpose": "marketing"},
            ),
            202,
        )
        snapshot = await _wait_sealed(agent, world, ws, queued["id"])
    return ws, demo["agent"], feed["feed_address"], snapshot


async def _erase(world: World, ws: str, *keys: str) -> list[dict[str, Any]]:
    requests = [
        ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/deletion-requests",
                json={"key": key, "key_type": "email"},
            ),
            202,
        )
        for key in keys
    ]
    for _ in range(3):
        await world.drain()
    return [
        ok(await world.client.get(f"/api/v1/workspaces/{ws}/deletion-requests/{r['id']}"))
        for r in requests
    ]


async def test_a_delivered_sibling_does_not_keep_the_feed_serving_the_person(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    ws, token, address, snapshot = await _feed_with_snapshot(world, demo_connection, "erase sib")
    await _approved(world, ws, token, snapshot["id"])
    assert FIRST in await _served(world, address)  # the first fetch delivers it
    await _approved(world, ws, token, snapshot["id"])  # a second, approved, not yet fetched

    (done,) = await _erase(world, ws, FIRST)
    assert done["status"] == "done"
    assert [(m["action"], m["delivered"]) for m in done["matches"]] == [("derive_child", True)]
    parent = ok(await world.client.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}"))
    assert parent["superseded_by_id"]
    assert FIRST not in await _served(world, address)


async def test_two_requests_for_one_snapshot_both_erase(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    """Both requests matched the same active snapshot; the second derivation found its parent
    superseded by the first and did nothing, and the request still said done."""
    ws, token, address, snapshot = await _feed_with_snapshot(world, demo_connection, "erase two")
    await _approved(world, ws, token, snapshot["id"])
    served = await _served(world, address)
    assert {FIRST, SECOND} <= served
    await _approved(world, ws, token, snapshot["id"])

    first, second = await _erase(world, ws, FIRST, SECOND)
    assert first["status"] == second["status"] == "done"
    remaining = await _served(world, address)
    assert FIRST not in remaining and SECOND not in remaining
    assert len(remaining) == len(served) - 2
