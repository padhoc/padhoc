"""What only people read. The audit log holds exact counts (a snapshot's rows, a delivery's
transport result), addresses and who did what, so no token reads it, whatever its kind: every
number a token reads is protected. The member list and user summaries are for people and for
the admin tokens that manage members, not for agents or consumers."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import QUERY, _wait_sealed, demo_workspace, err, ok

pytestmark = pytest.mark.db


async def test_no_token_reads_the_audit_log(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    owner = world.client
    demo = await demo_workspace(world, demo_connection, "audit readers")
    ws = demo["ws"]
    async with world.agent(demo["agent"]) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": QUERY, "purpose": "marketing"},
            ),
            202,
        )
        perturbed = (await _wait_sealed(agent, world, ws, queued["id"]))["rows"]["count"]
        # The audit run of the finding: the token read the exact count back here.
        err(
            await agent.get(f"/api/v1/workspaces/{ws}/audit", params={"object_id": queued["id"]}),
            403,
            "forbidden",
        )
        err(await agent.get(f"/api/v1/workspaces/{ws}/members"), 403, "forbidden")

    admin = ok(
        await owner.post(f"/api/v1/workspaces/{ws}/tokens", json={"kind": "admin", "name": "ops"})
    )
    async with world.agent(admin["token"]) as ops:
        err(await ops.get(f"/api/v1/workspaces/{ws}/audit"), 403, "forbidden")
        # Admin tokens add and remove members, so they may list them.
        assert ok(await ops.get(f"/api/v1/workspaces/{ws}/members"))["items"]

    # People still read the audit log, exact.
    exact = ok(await owner.get(f"/api/v1/workspaces/{ws}/snapshots/{queued['id']}"))["rows"][
        "count"
    ]
    events = ok(
        await owner.get(f"/api/v1/workspaces/{ws}/audit", params={"object_id": queued["id"]})
    )["items"]
    sealed = next(e for e in events if e["action"] == "snapshot.sealed")
    assert sealed["details"]["rows"] == exact
    assert isinstance(perturbed, int)


async def test_a_service_token_reads_no_members_or_audit(
    world: World, setup: dict[str, Any]
) -> None:
    ws, owner = setup["ws"], world.client
    me = ok(await owner.get("/api/v1/auth/me"))["user"]
    async with world.agent(setup["service"]) as service:
        for path in ("/audit", "/members", f"/users/{me['id']}", "/approvals"):
            err(await service.get(f"/api/v1/workspaces/{ws}{path}"), 403, "forbidden")
    members = ok(await owner.get(f"/api/v1/workspaces/{ws}/members"))["items"]
    assert me["email"] in {m["email"] for m in members}
    assert ok(await owner.get(f"/api/v1/workspaces/{ws}/users/{me['id']}"))["email"] == me["email"]
