"""Idempotency keys belong to whoever sent them. Unique per workspace and replayed for anyone,
they let one token take another's snapshot by its key, and squat a living list's delivery key
(made of the list's and the snapshot's ids) so the list's own delivery never happened."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, ok

pytestmark = pytest.mark.db

QUERY = {
    "source_id": "demo-club",
    "purpose": "marketing",
    "query": "SELECT email FROM marketing_contacts",
}


async def _token(world: World, ws: str, name: str) -> str:
    body = {"kind": "agent", "name": name, "purposes": ["marketing"]}
    return str(ok(await world.client.post(f"/api/v1/workspaces/{ws}/tokens", json=body))["token"])


async def test_a_key_returns_only_the_callers_own_work(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "idempotency scope")
    ws, owner = demo["ws"], world.client
    base = f"/api/v1/workspaces/{ws}"
    ok(
        await owner.post(
            f"{base}/destinations",
            json={"name": "Pull", "slug": "pull", "type": "pull", "config": {}},
        )
    )
    first, second = await _token(world, ws, "first"), await _token(world, ws, "second")

    # The same key from two tokens makes two snapshots; from one token, one.
    async with world.agent(first) as a, world.agent(second) as b:
        headers = {"Idempotency-Key": "k-1"}
        mine = ok(await a.post(f"{base}/snapshots", json=QUERY, headers=headers), 202)
        again = ok(await a.post(f"{base}/snapshots", json=QUERY, headers=headers), 202)
        theirs = ok(await b.post(f"{base}/snapshots", json=QUERY, headers=headers), 202)
    assert again["id"] == mine["id"] and theirs["id"] != mine["id"]
    squatter_snapshot = await _wait_sealed(owner, world, ws, theirs["id"])

    # A list's delivery key cannot be taken by another token before the list's snapshot seals.
    living = ok(
        await owner.post(f"{base}/lists", json={**QUERY, "name": "Weekly", "destination": "pull"})
    )
    async with world.agent(first) as a:
        refreshed = ok(await a.post(f"{base}/lists/{living['id']}/refresh"), 202)
    key = f"list:{living['id']}:{refreshed['id']}"
    async with world.agent(second) as b:
        ok(
            await b.post(
                f"{base}/deliveries",
                json={
                    "snapshot_id": squatter_snapshot["id"],
                    "destination": "pull",
                    "list_name": "x",
                },
                headers={"Idempotency-Key": key},
            ),
            202,
        )
    sealed = await _wait_sealed(owner, world, ws, refreshed["id"])
    assert [d["list_name"] for d in sealed["deliveries"]] == ["Weekly"]
