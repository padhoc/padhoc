"""A token limited to some purposes sees the snapshots, lists, deliveries and datasets of those
purposes only, as it already did for questions and describe_source: reading a snapshot,
list or dataset of another purpose went by its source alone."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db


async def test_a_token_reads_only_its_purposes(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "purpose scope")  # token: marketing
    base = f"/api/v1/workspaces/{demo['ws']}"
    owner = world.client
    service = {"source_id": "demo-club", "purpose": "service"}
    queued = ok(
        await owner.post(
            f"{base}/snapshots", json={**service, "query": "SELECT email FROM service_contacts"}
        ),
        202,
    )
    await _wait_sealed(owner, world, demo["ws"], queued["id"])
    listed = ok(
        await owner.post(
            f"{base}/lists",
            json={
                **service,
                "name": "Service notice",
                "query": "SELECT email FROM service_contacts",
            },
        )
    )

    token = demo["agent"]
    snapshot = await mcp_call(world, token, "get_snapshot", {"snapshot_id": queued["id"]})
    assert "unknown_snapshot" in snapshot.get("error", ""), snapshot
    snapshots = await mcp_call(world, token, "list_snapshots", {})
    assert queued["id"] not in {s["id"] for s in snapshots["snapshots"]}
    lists = await mcp_call(world, token, "list_lists", {})
    assert listed["id"] not in {item["id"] for item in lists["lists"]}
    one = await mcp_call(world, token, "get_list", {"list": listed["id"]})
    assert "unknown_list" in one.get("error", ""), one
    dataset = await mcp_call(
        world, token, "get_dataset", {"source": "demo-club", "dataset": "service_contacts"}
    )
    assert "unknown_dataset" in dataset.get("error", ""), dataset
    released = await mcp_call(
        world, token, "get_dataset", {"source": "demo-club", "dataset": "marketing_contacts"}
    )
    assert released["name"] == "marketing_contacts"

    async with world.agent(token) as agent:
        err(await agent.get(f"{base}/snapshots/{queued['id']}"), 404, "unknown_snapshot")
        items = ok(await agent.get(f"{base}/snapshots"))["items"]
        assert queued["id"] not in {s["id"] for s in items}
        err(await agent.get(f"{base}/lists/{listed['id']}"), 404, "unknown_list")
        err(
            await agent.get(f"{base}/sources/demo-club/datasets/service_contacts"),
            404,
            "unknown_dataset",
        )
    # People see everything, as before.
    ok(await owner.get(f"{base}/snapshots/{queued['id']}"))
    ok(await owner.get(f"{base}/sources/demo-club/datasets/service_contacts"))
