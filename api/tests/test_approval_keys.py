"""A connected app passes on what its people decided, with an approval key (ADR 0017): it names
the person and the file they were shown, stays within what an admin allowed it, and does
nothing else in the workspace."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db

ALL = "SELECT email, tier FROM marketing_contacts"
JESSE = {"id": "user-7", "name": "Jesse"}


@pytest.fixture(scope="module")
async def club(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    demo = await demo_workspace(world, demo_connection, "Approval keys")
    for slug in ("app", "other"):
        demo[slug] = ok(
            await world.client.post(
                f"/api/v1/workspaces/{demo['ws']}/destinations",
                json={"name": slug.title(), "slug": slug, "type": "pull", "config": {}},
            )
        )["id"]
    demo["key"] = await _key(world, demo["ws"], destination_ids=[demo["app"]])
    return demo


async def _key(world: World, ws: str, **scopes: Any) -> str:
    made = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "approval", "name": "The app", **scopes},
        )
    )
    assert made["token"].startswith("ph_approval_")
    return str(made["token"])


async def _request(
    world: World, club: dict[str, Any], list_name: str, *, to: str = "app", query: str = ALL
) -> dict[str, Any]:
    """An agent's delivery that waits for a person, as the agent reads it."""
    ws = club["ws"]
    async with world.agent(club["agent"]) as agent:
        made = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
            ),
            202,
        )
        await _wait_sealed(agent, world, ws, made["id"])
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={"snapshot_id": made["id"], "destination": to, "list_name": list_name},
            ),
            202,
        )
    assert delivery["status"] == "pending_approval"
    return dict(delivery)


async def _decide(
    app: httpx.AsyncClient, club: dict[str, Any], delivery: dict[str, Any], how: str, **body: Any
) -> httpx.Response:
    approval = delivery["approval"]
    sent = {"decided_by": JESSE, "fingerprint": approval["fingerprint"], **body}
    return await app.post(
        f"/api/v1/workspaces/{club['ws']}/approvals/{approval['id']}/{how}",
        json={k: v for k, v in sent.items() if v is not None},
    )


async def test_an_app_shows_a_request_and_passes_on_the_decision(
    world: World, club: dict[str, Any]
) -> None:
    ws = club["ws"]
    delivery = await _request(world, club, "november")
    async with world.agent(club["key"]) as app:
        waiting = ok(
            await app.get(
                f"/api/v1/workspaces/{ws}/approvals", params={"delivery_id": delivery["id"]}
            )
        )["items"]
        assert [w["approval"]["id"] for w in waiting] == [delivery["approval"]["id"]]
        shown = waiting[0]
        # Exact, for the person: what they read in Padhoc they read here.
        person = ok(
            await world.client.get(f"/api/v1/workspaces/{ws}/approvals/{shown['approval']['id']}")
        )
        assert shown["snapshot"]["rows"]["count"] == person["snapshot"]["rows"]["count"]
        assert shown["review_url"] == f"http://test/w/{ws}/approvals/{shown['approval']['id']}"
        assert shown["over_row_cap"] is False

        done = ok(await _decide(app, club, delivery, "approve", comment="Good to go"))
    assert done["delivery_status"] == "approved"
    assert done["approval"]["decided_by"] == {**JESSE, "app": "The app"}
    assert done["approval"]["decided_in"] == "app"

    # The agent reads that a person in the app decided, and why; not who.
    async with world.agent(club["agent"]) as agent:
        seen = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
    assert seen["approval"]["decided_in"] == "app" and seen["approval"]["decided_by"] is None
    assert seen["approval"]["comment"] == "Good to go" and seen["review_url"] is None

    events = ok(
        await world.client.get(
            f"/api/v1/workspaces/{ws}/audit", params={"object_id": delivery["approval"]["id"]}
        )
    )["items"]
    event = next(e for e in events if e["action"] == "approval.approved")
    assert event["actor_type"] == "token" and event["actor_label"] == "approval:The app"
    assert event["details"]["decided_by"] == {**JESSE, "according_to": "The app"}


async def test_a_decision_names_the_person_and_the_file(world: World, club: dict[str, Any]) -> None:
    delivery = await _request(world, club, "checked")
    async with world.agent(club["key"]) as app:
        for body, status, code in (
            ({"decided_by": None}, 422, "decided_by_required"),
            ({"decided_by": {"id": " ", "name": "Jesse"}}, 422, "decided_by_required"),
            ({"fingerprint": None}, 422, "fingerprint_required"),
            ({"fingerprint": "sha256:" + "0" * 64}, 409, "fingerprint_mismatch"),
        ):
            err(await _decide(app, club, delivery, "approve", **body), status, code)
        ok(await _decide(app, club, delivery, "reject", comment="Without Belgium, please"))
        err(await _decide(app, club, delivery, "approve"), 409, "approval_not_pending")
    # A logged-in person decides as themselves.
    other = await _request(world, club, "as myself")
    err(await _decide(world.client, club, other, "approve"), 422, "validation_failed")
    done = ok(await _decide(world.client, club, other, "approve", decided_by=None))
    assert done["approval"]["decided_in"] == "padhoc" and done["approval"]["decided_by"] is None


async def test_two_decisions_at_once_leave_one(world: World, club: dict[str, Any]) -> None:
    """The same request can be open in the app and in Padhoc."""
    delivery = await _request(world, club, "twice")
    async with world.agent(club["key"]) as app:
        answers = await asyncio.gather(
            _decide(app, club, delivery, "approve"),
            _decide(world.client, club, delivery, "reject", decided_by=None),
        )
    assert sorted(a.status_code for a in answers) == [200, 409]
    ws = club["ws"]
    final = ok(await world.client.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
    won = "approved" if answers[0].status_code == 200 else "rejected"
    assert final["status"] == won and final["approval"]["status"] == won


async def test_a_key_stays_within_its_scope(world: World, club: dict[str, Any]) -> None:
    ws = club["ws"]
    elsewhere = await _request(world, club, "elsewhere", to="other")
    here = await _request(world, club, "capped")
    async with world.agent(club["key"]) as app:
        listed = ok(await app.get(f"/api/v1/workspaces/{ws}/approvals"))["items"]
        assert elsewhere["approval"]["id"] not in {i["approval"]["id"] for i in listed}
        err(await _decide(app, club, elsewhere, "approve"), 404, "not_found")
    wrong_purpose = await _key(world, ws, purposes=["analysis"])
    async with world.agent(wrong_purpose) as app:
        assert ok(await app.get(f"/api/v1/workspaces/{ws}/approvals"))["items"] == []
        err(await _decide(app, club, here, "approve"), 404, "not_found")
    # Over its row cap the app still shows the request, and can only turn it down.
    small = await _key(world, ws, max_delivery_rows=3)
    async with world.agent(small) as app:
        detail = ok(await app.get(f"/api/v1/workspaces/{ws}/approvals/{here['approval']['id']}"))
        assert detail["over_row_cap"] is True
        err(await _decide(app, club, here, "approve"), 403, "row_cap_exceeded")
        ok(await _decide(app, club, here, "reject"))


async def test_a_key_does_nothing_but_approvals(world: World, club: dict[str, Any]) -> None:
    """Every route of a workspace but the approvals refuses it, also one added later."""
    ws = club["ws"]
    nowhere = "00000000-0000-0000-0000-000000000000"
    checked = 0
    async with world.agent(club["key"]) as app:
        for path, operations in world.app.openapi()["paths"].items():
            if "{workspace_id}" not in path or "/approvals" in path or "/feeds/" in path:
                continue
            url = path.replace("{workspace_id}", ws)
            while "{" in url:
                url = url[: url.index("{")] + nowhere + url[url.index("}") + 1 :]
            for method in operations:
                # No body: the key is refused before anything reads one.
                response = await app.request(method.upper(), url)
                assert response.status_code == 403, (method, path, response.text[:200])
                checked += 1
        assert checked > 40
        assert ok(await app.get("/api/v1/auth/me"))["token"]["kind"] == "approval"
    refused = await mcp_call(world, club["key"], "list_sources", {})
    assert "only agent tokens" in refused["error"]


async def test_only_a_logged_in_manager_makes_a_key(world: World, club: dict[str, Any]) -> None:
    """An admin token works on the MCP tools: one that could make a key would approve what it
    asked for itself."""
    tokens = f"/api/v1/workspaces/{club['ws']}/tokens"
    admin = ok(await world.client.post(tokens, json={"kind": "admin", "name": "ops"}))["token"]
    async with world.agent(admin) as ops:
        err(await ops.post(tokens, json={"kind": "approval", "name": "mine"}), 403, "forbidden")
        delivery = await _request(world, club, "not by itself")
        err(await _decide(ops, club, delivery, "approve"), 403, "forbidden")
    async with world.agent(club["agent"]) as agent:
        err(await _decide(agent, club, delivery, "approve"), 403, "forbidden")
    err(
        await world.client.post(
            tokens, json={"kind": "approval", "name": "carrier", "carry_deliveries": True}
        ),
        422,
        "validation_failed",
    )


async def test_a_waiting_delivery_tells_the_agent_where_a_person_decides(
    world: World, club: dict[str, Any]
) -> None:
    delivery = await _request(world, club, "linked")
    expected = f"http://test/w/{club['ws']}/approvals/{delivery['approval']['id']}"
    assert delivery["review_url"] == expected
    seen = await mcp_call(world, club["agent"], "get_delivery", {"delivery_id": delivery["id"]})
    assert seen["review_url"] == expected


async def test_a_refresh_is_measured_against_what_a_person_in_an_app_approved(
    world: World, club: dict[str, Any]
) -> None:
    """``max_change`` needs a person's decision to measure against; one in an app counts."""
    ws = club["ws"]
    rule = {"purpose": "marketing", "max_rows": 100_000, "max_change": 0.2}
    ok(
        await world.client.patch(
            f"/api/v1/workspaces/{ws}/destinations/app", json={"auto_approve": [rule]}
        )
    )
    try:
        first = await _request(world, club, "weekly")
        async with world.agent(club["key"]) as app:
            ok(await _decide(app, club, first, "approve"))
        async with world.agent(club["agent"]) as agent:
            made = ok(
                await agent.post(
                    f"/api/v1/workspaces/{ws}/snapshots",
                    json={"source_id": "demo-club", "query": ALL, "purpose": "marketing"},
                ),
                202,
            )
            await _wait_sealed(agent, world, ws, made["id"])
            again = ok(
                await agent.post(
                    f"/api/v1/workspaces/{ws}/deliveries",
                    json={"snapshot_id": made["id"], "destination": "app", "list_name": "weekly"},
                ),
                202,
            )
        assert again["status"] == "approved" and again["approval"]["decided_in"] == "rule"
    finally:
        ok(
            await world.client.patch(
                f"/api/v1/workspaces/{ws}/destinations/app", json={"auto_approve": []}
            )
        )


async def test_a_decision_reaches_the_channels_and_no_inbox(
    world: World, club: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[dict[str, Any]] = []

    async def post_webhook(url: str, secret: str | None, event: dict[str, Any]) -> None:
        sent.append(event)

    monkeypatch.setattr("padhoc_core.notify.hooks.post_webhook", post_webhook)
    ws = club["ws"]
    channel = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/channels",
            json={
                "type": "webhook",
                "name": "app",
                "url": "https://app.example/hook",
                "types": ["approval_decided"],
            },
        )
    )
    try:
        delivery = await _request(world, club, "told")
        async with world.agent(club["key"]) as app:
            ok(await _decide(app, club, delivery, "reject"))
        await world.drain()
    finally:
        await world.client.delete(f"/api/v1/workspaces/{ws}/channels/{channel['id']}")
    assert [(e["event"], e["approval_id"]) for e in sent] == [
        ("approval_decided", delivery["approval"]["id"])
    ]
    assert "Jesse" not in str(sent)
    inbox = ok(await world.client.get(f"/api/v1/workspaces/{ws}/inbox"))["items"]
    assert "approval_decided" not in {item["type"] for item in inbox}
    preferences = ok(await world.client.get(f"/api/v1/workspaces/{ws}/notification-preferences"))
    assert "approval_decided" not in preferences["preferences"]


def test_a_sign_in_link_only_returns_to_a_page_of_the_console() -> None:
    from padhoc_core.services.auth import console_path

    assert console_path("/w/3f2a/approvals/9b-1") == "/w/3f2a/approvals/9b-1"
    for value in (None, "", "/", "//evil.example", "https://evil.example", "/w/x?next=/y", "/\\e"):
        assert console_path(value) is None, value
