"""Approval rules decide on one frozen file (ADR 0010): the first delivery of a list meets a
person, refreshes go by rule while they stay close to what that person saw."""

from __future__ import annotations

import time
from typing import Any

import httpx
import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, err, ok

pytestmark = pytest.mark.db

RULE = {
    "purpose": "marketing",
    "max_rows": 100_000,
    "columns": ["email", "tier"],
    "max_change": 0.2,
    "max_per_day": 2,
}


async def _snapshot(agent: httpx.AsyncClient, world: World, ws: str, query: str) -> dict[str, Any]:
    created = ok(
        await agent.post(
            f"/api/v1/workspaces/{ws}/snapshots",
            json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
        ),
        202,
    )
    return await _wait_sealed(agent, world, ws, created["id"])


async def _deliver(
    agent: httpx.AsyncClient, world: World, ws: str, query: str, list_name: str = "weekly"
) -> dict[str, Any]:
    snapshot = await _snapshot(agent, world, ws, query)
    delivery = ok(
        await agent.post(
            f"/api/v1/workspaces/{ws}/deliveries",
            json={"snapshot_id": snapshot["id"], "destination": "ruled", "list_name": list_name},
        ),
        202,
    )
    return dict(delivery)


def _failed(delivery: dict[str, Any]) -> list[str]:
    check = delivery["approval"]["rule_check"]
    return [f["condition"] for result in check["results"] for f in result["failed"]]


async def _person_check(world: World, ws: str, delivery: dict[str, Any]) -> dict[str, Any]:
    """A token sees which conditions failed; the facts (exact rows, who entered and left) and
    the messages quoting them are for people (ADR 0013)."""
    seen = delivery["approval"]["rule_check"]
    assert "facts" not in seen
    assert all(set(f) == {"condition"} for result in seen["results"] for f in result["failed"])
    person = ok(await world.client.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
    return dict(person["approval"]["rule_check"])


@pytest.fixture(scope="module")
async def ruled(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    return await demo_workspace(world, demo_connection, "Ruled club")


async def test_rules_approve_refreshes_close_to_what_a_person_saw(
    world: World, ruled: dict[str, Any]
) -> None:
    ws, client = ruled["ws"], world.client
    destination = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Ruled",
                "slug": "ruled",
                "type": "pull",
                "config": {},
                "auto_approve": [RULE],
            },
        )
    )
    rule = destination["auto_approve"][0]
    assert rule["id"] and rule["version"] == 1 and destination["requires_approval"] is False

    async with world.agent(ruled["agent"]) as agent:
        listed = ok(await agent.get(f"/api/v1/workspaces/{ws}/destinations"))["items"]
        assert (
            next(d for d in listed if d["slug"] == "ruled")["auto_approve"][0]["max_change"] == 0.2
        )

        first = await _deliver(
            agent, world, ws, "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4000"
        )
        assert first["status"] == "pending_approval"
        assert _failed(first) == ["max_change"], "the first delivery of a list meets a person"
        ok(
            await client.post(
                f"/api/v1/workspaces/{ws}/approvals/{first['approval']['id']}/approve",
                json={"comment": "looks right"},
            )
        )

        refresh = await _deliver(
            agent, world, ws, "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4100"
        )
        assert refresh["status"] == "approved" and refresh["approval"]["auto"] is True
        assert refresh["approval"]["rule_check"]["approved_by"] == {
            "rule_id": rule["id"],
            "version": 1,
        }
        check = await _person_check(world, ws, refresh)
        assert check["approved_by"] == {"rule_id": rule["id"], "version": 1}
        change = check["facts"]["change"]
        assert 0 < change["fraction"] < 0.2 and change["left"] == 0 and change["entered"] > 0
        assert change["measured_against"]["delivery_id"] == first["id"]

        drifted = await _deliver(
            agent, world, ws, "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 8000"
        )
        assert drifted["status"] == "pending_approval" and _failed(drifted) == ["max_change"]
        message = (await _person_check(world, ws, drifted))["results"][0]["failed"][0]["message"]
        assert "changed since the delivery a person approved" in message

        wider = await _deliver(
            agent,
            world,
            ws,
            "SELECT email, tier, first_name FROM marketing_contacts WHERE fan_id <= 4050",
        )
        assert _failed(wider) == ["columns"]

        second = await _deliver(
            agent, world, ws, "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4150"
        )
        assert second["approval"]["auto"] is True
        second_check = await _person_check(world, ws, second)
        assert second_check["facts"]["change"]["measured_against"]["delivery_id"] == first["id"], (
            "measured against the person's approval, not the last automatic one"
        )
        third = await _deliver(
            agent, world, ws, "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4120"
        )
        assert third["status"] == "pending_approval" and _failed(third) == ["max_per_day"]

        other_list = await _deliver(
            agent,
            world,
            ws,
            "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4100",
            list_name="other",
        )
        assert "max_change" in _failed(other_list), "a new list name has nothing to measure against"

    import padhoc_worker.tasks as tasks

    assert await tasks.rule_approvals_digest(timestamp=int(time.time()) + 1) >= 1
    inbox = ok(await client.get(f"/api/v1/workspaces/{ws}/inbox"))["items"]
    digest = next(n for n in inbox if n["type"] == "rule_approvals_digest")
    assert "deliveries approved by rule" in digest["title"] and "as 'weekly'" in digest["body"]

    changed = ok(
        await client.patch(
            f"/api/v1/workspaces/{ws}/destinations/ruled",
            json={"auto_approve": [{**rule, "max_change": 0.1}]},
        )
    )
    assert changed["auto_approve"][0]["id"] == rule["id"]
    assert changed["auto_approve"][0]["version"] == 2
    unchanged = ok(
        await client.patch(
            f"/api/v1/workspaces/{ws}/destinations/ruled",
            json={"auto_approve": changed["auto_approve"]},
        )
    )
    assert unchanged["auto_approve"][0]["version"] == 2
    audit = ok(await client.get(f"/api/v1/workspaces/{ws}/audit?action=destination.updated"))
    assert any((e["details"].get("auto_approve") or {}).get("before") for e in audit["items"]), (
        "rule changes keep the rule before and after"
    )

    async with world.agent(ruled["agent"]) as agent:
        err(
            await agent.patch(
                f"/api/v1/workspaces/{ws}/destinations/ruled", json={"auto_approve": []}
            ),
            403,
            "forbidden",
        )
