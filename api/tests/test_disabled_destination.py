"""Disabling a destination stops what is under way: no grant to carry its files, no approval
by a rule while a file renders, no push that was queued. Before, only new requests and service
grants were stopped."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db


async def test_a_disabled_destination_stops_carrying_and_rules(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "disabled destination")
    ws, owner = demo["ws"], world.client
    base = f"/api/v1/workspaces/{ws}"
    ok(
        await owner.post(
            f"{base}/destinations",
            json={
                "name": "Ads",
                "slug": "ads",
                "type": "agent",
                "config": {"platform": "other", "account": "acct_0002"},
                "auto_approve": [{"purpose": "marketing", "max_rows": 100000}],
            },
        )
    )
    carrier = ok(
        await owner.post(
            f"{base}/tokens",
            json={
                "kind": "agent",
                "name": "c",
                "purposes": ["marketing"],
                "carry_deliveries": True,
            },
        )
    )["token"]
    query = {"source_id": "demo-club", "purpose": "marketing"}
    queued = ok(
        await owner.post(
            f"{base}/snapshots", json={**query, "query": "SELECT email FROM marketing_contacts"}
        ),
        202,
    )
    snapshot = await _wait_sealed(owner, world, ws, queued["id"])
    deliver = {"snapshot_id": snapshot["id"], "destination": "ads", "list_name": "NL"}

    # Approved by the rule while enabled, then disabled before it is carried.
    approved = await mcp_call(world, carrier, "deliver_snapshot", deliver)
    await world.drain()
    early = await mcp_call(
        world, carrier, "request_delivery_grant", {"delivery_id": approved["id"]}
    )
    assert early["grant"].startswith("ph_grant_")
    # Requested while enabled, rendered after it was disabled: the rule does not decide.
    waiting = await mcp_call(world, carrier, "deliver_snapshot", {**deliver, "list_name": "BE"})
    ok(await owner.patch(f"{base}/destinations/ads", json={"enabled": False}))
    await world.drain()

    late = await mcp_call(world, carrier, "request_delivery_grant", {"delivery_id": approved["id"]})
    assert "destination_disabled" in late.get("error", ""), late
    async with world.agent(carrier) as sandbox:
        redeemed = await sandbox.post(f"{base}/grants/redeem", json={"grant": early["grant"]})
    assert (
        redeemed.status_code == 409 and redeemed.json()["error"]["code"] == "destination_disabled"
    )
    pending = ok(await owner.get(f"{base}/deliveries/{waiting['id']}"))
    assert pending["status"] == "pending_approval" and pending["approval"]["status"] == "pending"
