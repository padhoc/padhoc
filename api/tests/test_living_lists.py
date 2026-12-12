"""Living lists and feeds (ADR 0011): the agent saves a definition and refreshes it on its own
schedule; each refresh is a sealed child snapshot that the destination's rules or a person
approve; a platform pulls the latest approved file from a feed address."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
import pytest

from .conftest import World
from .flows import demo_workspace, err, ok

pytestmark = pytest.mark.db

FIRST = "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4000"
SECOND = "SELECT email, tier FROM marketing_contacts WHERE fan_id <= 4100"


@pytest.fixture(scope="module")
async def lists(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    created = await demo_workspace(world, demo_connection, "Lists club")
    ws, client = created["ws"], world.client
    feed = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Weekly feed",
                "slug": "weekly-feed",
                "type": "feed",
                "config": {},
                "auto_approve": [{"purpose": "marketing", "max_rows": 100_000, "max_change": 0.2}],
            },
        )
    )
    other = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Other", "slug": "other", "type": "pull", "config": {}},
        )
    )
    scoped = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={
                "kind": "agent",
                "name": "scoped",
                "purposes": ["marketing"],
                "destination_ids": [other["id"]],
            },
        )
    )
    return {**created, "feed": feed, "scoped": scoped["token"]}


async def _sealed_refresh(
    agent: httpx.AsyncClient, world: World, ws: str, list_ref: str
) -> dict[str, Any]:
    snapshot = ok(await agent.post(f"/api/v1/workspaces/{ws}/lists/{list_ref}/refresh"), 202)
    assert snapshot["status"] == "queued"
    await world.drain()
    await world.drain()
    return dict(ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}")))


async def _only_delivery(agent: httpx.AsyncClient, ws: str, snapshot_id: str) -> dict[str, Any]:
    items = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries?snapshot_id={snapshot_id}"))[
        "items"
    ]
    assert len(items) == 1, items
    return dict(ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{items[0]['id']}")))


async def _exact_rows(person: httpx.AsyncClient, ws: str, snapshot_id: str) -> int:
    """A person in the console sees the exact count; a token sees it perturbed (ADR 0013)."""
    return int(
        ok(await person.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot_id}"))["rows"]["count"]
    )


async def test_a_living_list_refreshes_into_a_feed(world: World, lists: dict[str, Any]) -> None:
    ws, client, feed = lists["ws"], world.client, lists["feed"]
    address = feed["feed_address"]
    assert address and address.startswith("http://test/api/v1/feeds/")
    seen: list[str] = []

    async with world.agent(lists["agent"]) as agent:
        destinations = await agent.get(f"/api/v1/workspaces/{ws}/destinations")
        seen.append(destinations.text)
        assert (
            next(d for d in destinations.json()["items"] if d["slug"] == "weekly-feed")["transport"]
            == "feed"
        )

        saved = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/lists",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": FIRST,
                    "name": "Weekly gold",
                    "destination": "weekly-feed",
                },
            )
        )
        assert saved["version"] == 1 and saved["series"] == [] and saved["person_approved"] is None
        assert saved["destination"]["slug"] == "weekly-feed"

        first = await _sealed_refresh(agent, world, ws, "weekly-gold")
        assert first["status"] == "sealed" and first["parent_id"] is None
        delivery = await _only_delivery(agent, ws, first["id"])
        seen.append(str(delivery))
        assert delivery["status"] == "pending_approval" and delivery["list_name"] == "Weekly gold"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=world.app), base_url="http://test"
        ) as platform:
            path = address.removeprefix("http://test") + "/weekly-gold.csv"
            err(await platform.get(path), 404, "unknown_feed_list")  # nothing approved yet
            ok(
                await client.post(
                    f"/api/v1/workspaces/{ws}/approvals/{delivery['approval']['id']}/approve",
                    json={},
                )
            )
            fetched = await platform.get(path)
            assert fetched.status_code == 200 and fetched.headers["content-type"].startswith(
                "text/csv"
            )
            rows = list(csv.reader(io.StringIO(fetched.text)))
            assert rows[0] == ["email", "tier"] and len(rows) - 1 == await _exact_rows(
                client, ws, first["id"]
            ), "the file has the exact count a person sees; the agent saw it perturbed"
            assert fetched.headers["x-padhoc-snapshot"] == str(first["number"])

            err(
                await platform.get("/api/v1/feeds/not-the-secret/weekly-gold.csv"),
                404,
                "unknown_feed",
            )

            saved = ok(
                await agent.post(
                    f"/api/v1/workspaces/{ws}/lists",
                    json={
                        "source_id": "demo-club",
                        "purpose": "marketing",
                        "query": SECOND,
                        "name": "Weekly gold",
                        "destination": "weekly-feed",
                    },
                )
            )
            assert saved["version"] == 2 and saved["person_approved"]["snapshot_id"] == first["id"]

            second = await _sealed_refresh(agent, world, ws, saved["id"])
            assert second["parent_id"] == first["id"]
            assert (
                second["report"]["diff"]["added"] > 0
                and second["report"]["diff"]["removed"] is None
            )
            refreshed = await _only_delivery(agent, ws, second["id"])
            assert refreshed["status"] == "approved" and refreshed["approval"]["auto"] is True

            newer = await platform.get(path)
            assert len(list(csv.reader(io.StringIO(newer.text)))) - 1 == await _exact_rows(
                client, ws, second["id"]
            )
            assert newer.headers["etag"] != fetched.headers["etag"]

        previous = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
        assert previous["status"] == "delivered", "replaced after a platform fetched it"

        described = ok(await agent.get(f"/api/v1/workspaces/{ws}/lists/weekly-gold"))
        seen.append(str(described))
        assert [d["approved_by"] for s in described["series"] for d in s["deliveries"]] == [
            "rule",
            "person",
        ]

    assert not any("/feeds/" in text for text in seen), "the agent never sees the feed address"
    audit = ok(await client.get(f"/api/v1/workspaces/{ws}/audit?action=feed.fetched"))["items"]
    assert len(audit) == 2 and audit[0]["details"]["list_name"] == "Weekly gold"


async def test_lists_respect_the_token_that_refreshes(world: World, lists: dict[str, Any]) -> None:
    ws, client = lists["ws"], world.client
    async with world.agent(lists["scoped"]) as scoped:
        err(
            await scoped.post(
                f"/api/v1/workspaces/{ws}/lists",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": FIRST,
                    "name": "Not mine",
                    "destination": "weekly-feed",
                },
            ),
            403,
            "destination_not_allowed",
        )
        err(
            await scoped.post(f"/api/v1/workspaces/{ws}/lists/weekly-gold/refresh"),
            403,
            "forbidden",
        )
        body = err(
            await scoped.post(
                f"/api/v1/workspaces/{ws}/lists",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": "SELECT email FROM marketing_contacts WHERE email LIKE 'a%'",
                    "name": "Sneaky",
                },
            ),
            422,
            "query_rejected",
        )
        assert body["details"]["problems"][0]["code"] == "sensitive_filter"

    temporary = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "temporary", "purposes": ["marketing"]},
        )
    )
    async with world.agent(temporary["token"]) as agent:
        snapshot = ok(await agent.post(f"/api/v1/workspaces/{ws}/lists/weekly-gold/refresh"), 202)
    ok(await client.delete(f"/api/v1/workspaces/{ws}/tokens/{temporary['id']}"))
    await world.drain()
    await world.drain()
    async with world.agent(lists["agent"]) as agent:
        items = ok(
            await agent.get(f"/api/v1/workspaces/{ws}/deliveries?snapshot_id={snapshot['id']}")
        )["items"]
    assert items == [], "a revoked token's refresh is sealed but not delivered"
    skipped = ok(await client.get(f"/api/v1/workspaces/{ws}/audit?action=list.delivery_skipped"))
    assert skipped["items"][0]["details"]["snapshot_id"] == snapshot["id"]
