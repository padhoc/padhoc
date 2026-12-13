"""A bodiless cookie POST passed the CSRF check, on the reasoning that an HTML form always
sends a content type. A same-site page (a sibling subdomain, another localhost port) can still
send one with ``fetch(url, {method: "POST", mode: "no-cors", credentials: "include"})`` or
``navigator.sendBeacon(url)``: SameSite=Lax lets the cookie through and no preflight runs. An
owner who opened such a page activated a destination an agent had proposed."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, err, ok

pytestmark = pytest.mark.db


async def test_a_bodiless_cookie_post_is_refused(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    # Its own workspace: the destination it activates must not show up in other tests.
    demo = await demo_workspace(world, demo_connection, "csrf")
    ws, owner = demo["ws"], world.client
    async with world.agent(demo["agent"]) as agent:
        proposal = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/destinations/proposals",
                json={"name": "csrf-probe", "platform": "other", "account": "acct-1"},
            ),
            201,
        )
        url = f"/api/v1/workspaces/{ws}/destinations/{proposal['slug']}/activate"
        assert (await agent.post(url, json={})).status_code == 403  # tokens can't (control)

    err(await owner.post(url, content=b"x", headers={"Content-Type": "text/plain"}), 403, "csrf")
    form = {"Content-Type": "application/x-www-form-urlencoded"}
    err(await owner.post(url, content=b"", headers=form), 403, "csrf")

    # What sendBeacon or a no-cors fetch without a body sends: the cookie, no content type.
    request = owner.build_request("POST", url)
    request.headers.pop("content-type", None)
    request.headers["content-length"] = "0"
    assert "cookie" in request.headers
    err(await owner.send(request), 403, "csrf")
    still = ok(await owner.get(f"/api/v1/workspaces/{ws}/destinations/{proposal['slug']}"))
    assert still["state"] == "proposed"

    # The console sends application/json on every mutation, body or not.
    activated = ok(await owner.post(url, json={}))
    assert activated["state"] == "active" and activated["enabled"] is True


async def test_bodiless_deletes_still_work_from_the_console(
    world: World, setup: dict[str, Any]
) -> None:
    """A cross-origin DELETE always needs a preflight, so a bodiless one stays allowed."""
    ws, owner = setup["ws"], world.client
    created = ok(
        await owner.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"name": "csrf-delete", "kind": "agent"},
        )
    )
    request = owner.build_request("DELETE", f"/api/v1/workspaces/{ws}/tokens/{created['id']}")
    request.headers.pop("content-type", None)
    assert ok(await owner.send(request)) is not None
