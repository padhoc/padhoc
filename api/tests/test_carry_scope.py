"""Carrying a delivery holds the carrier to the scopes request_delivery holds the requester to:
its purposes and its row cap. A delivery a token asked for is carried by that token, so another
carrier can neither take the file nor revoke the requester's grant."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db


async def _token(world: World, ws: str, name: str, **scopes: Any) -> str:
    body = {"kind": "agent", "name": name, "carry_deliveries": True, **scopes}
    return str(ok(await world.client.post(f"/api/v1/workspaces/{ws}/tokens", json=body))["token"])


async def _approved(world: World, ws: str, delivery_id: str) -> None:
    await world.drain()
    person = ok(await world.client.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery_id}"))
    approval = person["approval"]["id"]
    ok(await world.client.post(f"/api/v1/workspaces/{ws}/approvals/{approval}/approve", json={}))


async def test_a_carrier_keeps_its_scopes_and_its_own_deliveries(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "carry scope")
    ws, owner = demo["ws"], world.client
    base = f"/api/v1/workspaces/{ws}"
    dest = ok(
        await owner.post(
            f"{base}/destinations",
            json={
                "name": "Ads",
                "slug": "ads",
                "type": "agent",
                "config": {"platform": "other", "account": "acct_0001"},
            },
        )
    )
    scoped = {"destination_ids": [dest["id"]]}
    requester = await _token(world, ws, "requester", purposes=["marketing"], **scoped)
    other = await _token(world, ws, "other", purposes=["marketing"], **scoped)
    analysis = await _token(world, ws, "analysis", purposes=["analysis"], **scoped)
    capped = await _token(
        world, ws, "capped", purposes=["marketing"], max_delivery_rows=1, **scoped
    )

    queued = ok(
        await owner.post(
            f"{base}/snapshots",
            json={
                "source_id": "demo-club",
                "purpose": "marketing",
                "query": "SELECT email FROM marketing_contacts",
            },
        ),
        202,
    )
    snapshot = await _wait_sealed(owner, world, ws, queued["id"])
    deliver = {"snapshot_id": snapshot["id"], "destination": "ads", "list_name": "NL"}
    asked = await mcp_call(world, requester, "deliver_snapshot", deliver)
    await _approved(world, ws, asked["id"])

    mine = await mcp_call(world, requester, "request_delivery_grant", {"delivery_id": asked["id"]})
    assert mine["grant"].startswith("ph_grant_")
    for token, refusal in ((other, "not_requester"), (analysis, "unknown_delivery")):
        taken = await mcp_call(world, token, "request_delivery_grant", {"delivery_id": asked["id"]})
        assert refusal in taken.get("error", ""), taken
    async with world.agent(requester) as sandbox:
        ok(await sandbox.post(f"{base}/grants/redeem", json={"grant": mine["grant"]}))

    # A delivery a person asked for may be carried by any carrier, within its own row cap.
    person = ok(await owner.post(f"{base}/deliveries", json={**deliver, "list_name": "BE"}), 202)
    await _approved(world, ws, person["id"])
    over = await mcp_call(world, capped, "request_delivery_grant", {"delivery_id": person["id"]})
    assert "row_cap_exceeded" in over.get("error", ""), over
    fits = await mcp_call(world, other, "request_delivery_grant", {"delivery_id": person["id"]})
    assert fits["grant"].startswith("ph_grant_")
