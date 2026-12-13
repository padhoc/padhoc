"""deliver_snapshot, propose_destination and propose_segment had no budget: one token asked for
the same sealed snapshot ten times under ten list names and got ten renditions, ten approval
requests and a round of e-mail and webhook posts for each, and every new proposal mailed the
admins too. Delivery requests and proposals now have hourly per-token budgets, and asking again
for a delivery that is still open returns that one."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, mcp_call, ok

pytestmark = pytest.mark.db

DEFINITION = {"where": [{"field": "country", "in": ["NL", "BE"]}], "columns": ["tier"]}


async def test_delivery_requests_and_proposals_have_a_budget(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "delivery budget")
    ws, token, owner = demo["ws"], demo["agent"], world.client
    base = f"/api/v1/workspaces/{ws}"
    limits = {"rate_limit_deliveries_per_hour": 3, "rate_limit_proposals_per_hour": 2}
    ok(await owner.patch(base, json={"settings": limits}))
    ok(
        await owner.post(
            f"{base}/destinations",
            json={
                "name": "Fans on Meta",
                "slug": "fans-meta",
                "type": "agent",
                "config": {"platform": "meta", "account": "act_0000000001"},
            },
        )
    )
    snapshot = await mcp_call(
        world,
        token,
        "create_snapshot",
        {"source": "demo-club", "purpose": "marketing", "definition": DEFINITION},
    )
    await world.drain()

    def deliver(name: str) -> dict[str, Any]:
        return {"snapshot_id": snapshot["id"], "destination": "fans-meta", "list_name": name}

    # Asking again for the same open delivery returns it and costs nothing.
    first = await mcp_call(world, token, "deliver_snapshot", deliver("List 0"))
    again = await mcp_call(world, token, "deliver_snapshot", deliver("List 0"))
    assert again["id"] == first["id"]
    for name in ("List 1", "List 2"):
        # A delivery has an ``error`` field of its own: a refused call puts text in it.
        delivery = await mcp_call(world, token, "deliver_snapshot", deliver(name))
        assert delivery.get("error") is None
    refused = await mcp_call(world, token, "deliver_snapshot", deliver("List 3"))
    assert "rate_limited" in refused["error"]
    await world.drain()
    deliveries = ok(await owner.get(f"{base}/deliveries"))["items"]
    assert len({d["id"] for d in deliveries if d["destination"]["slug"] == "fans-meta"}) == 3

    # Proposals of destinations and segments share one budget.
    for name in ("Proposed one", "Proposed two"):
        proposal = {"name": name, "platform": "other", "account": "acct-1"}
        assert "error" not in await mcp_call(world, token, "propose_destination", proposal)
    over = await mcp_call(
        world, token, "propose_destination", {"name": "Three", "platform": "other", "account": "a"}
    )
    assert "rate_limited" in over["error"]
    segment = {
        "source": "demo-club",
        "slug": "gold_only",
        "name": "Gold",
        "definition": "tier = 'gold'",
        "datasets": ["marketing_contacts"],
    }
    assert "rate_limited" in (await mcp_call(world, token, "propose_segment", segment))["error"]
