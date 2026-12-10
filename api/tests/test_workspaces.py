"""Creating a workspace from the console: a logged-in person gives a name and becomes owner of
a workspace with its own keys and purposes. The slug is Padhoc's to choose unless one is given."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import err, ok

pytestmark = pytest.mark.db


async def test_a_person_creates_a_workspace_and_owns_it(
    world: World, setup: dict[str, Any]
) -> None:
    client = world.client
    created = ok(await client.post("/api/v1/workspaces", json={"name": "  Second team "}))
    assert created["name"] == "Second team" and created["slug"] == "second-team"
    assert created["role"] == "owner"

    ws = created["id"]
    mine = {w["id"]: w for w in ok(await client.get("/api/v1/auth/me"))["workspaces"]}
    assert mine[ws] == {"id": ws, "slug": "second-team", "name": "Second team", "role": "owner"}
    assert setup["ws"] in mine, "the first workspace is still there"

    assert ok(await client.get(f"/api/v1/workspaces/{ws}"))["role"] == "owner"
    purposes = ok(await client.get(f"/api/v1/workspaces/{ws}/purposes"))["items"]
    assert {p["slug"] for p in purposes} == {"marketing", "service", "legal_notice", "analysis"}
    # Its own signing key, and nothing of the first workspace's.
    key = ok(await client.get(f"/api/v1/workspaces/{ws}/public-key"))["public_key"]
    assert key != ok(await client.get(f"/api/v1/workspaces/{setup['ws']}/public-key"))["public_key"]
    assert ok(await client.get(f"/api/v1/workspaces/{ws}/sources"))["items"] == []


async def test_a_name_that_is_taken_gets_a_numbered_slug(
    world: World, setup: dict[str, Any]
) -> None:
    client = world.client
    slugs = [
        ok(await client.post("/api/v1/workspaces", json={"name": "Twin team"}))["slug"]
        for _ in range(3)
    ]
    assert slugs == ["twin-team", "twin-team-2", "twin-team-3"]
    # A name with nothing a slug can hold still makes a workspace.
    symbols = ok(await client.post("/api/v1/workspaces", json={"name": "!!!"}))
    assert symbols["name"] == "!!!" and symbols["slug"].startswith("workspace")
    # A long name leaves room for the number.
    long_name = "a" * 80
    long_slugs = [
        ok(await client.post("/api/v1/workspaces", json={"name": long_name}))["slug"]
        for _ in range(3)
    ]
    assert long_slugs == ["a" * 64, "a" * 62 + "-2", "a" * 62 + "-3"]


async def test_a_slug_someone_asked_for_is_not_changed(world: World, setup: dict[str, Any]) -> None:
    client = world.client
    body = {"name": "Chosen", "slug": "chosen-slug"}
    assert ok(await client.post("/api/v1/workspaces", json=body))["slug"] == "chosen-slug"
    err(await client.post("/api/v1/workspaces", json=body), 409, "conflict")
    err(
        await client.post("/api/v1/workspaces", json={"name": "Chosen", "slug": "Not A Slug"}),
        422,
        "validation_failed",
    )
    err(await client.post("/api/v1/workspaces", json={"name": "   "}), 422, "validation_failed")


async def test_a_token_cannot_create_a_workspace(world: World, setup: dict[str, Any]) -> None:
    async with world.agent(setup["agent"]) as agent:
        err(
            await agent.post("/api/v1/workspaces", json={"name": "By a token"}), 401, "unauthorized"
        )
    mine = ok(await world.client.get("/api/v1/auth/me"))["workspaces"]
    assert all(w["name"] != "By a token" for w in mine)
