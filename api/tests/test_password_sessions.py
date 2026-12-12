"""A new password ends what the old one opened. Changing it, or an operator's reset, left every
other session and every unused sign-in link working, for up to fourteen days: the recovery step
after a stolen cookie did not recover anything."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from padhoc_core.audit import Actor
from padhoc_core.config import get_settings
from padhoc_core.services import auth as auth_service

from .conftest import World
from .flows import ok

pytestmark = pytest.mark.db


def _browser(world: World) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=world.app), base_url="http://test")


async def _magic_link(world: World, email: str) -> str:
    async with world.app.state.database.session() as session:
        user = await auth_service.get_user_by_email(session, email)
        assert user is not None
        link = await auth_service.create_magic_link(session, get_settings(), user)
        await session.commit()
    return str(link)


async def test_a_new_password_ends_other_sessions_and_links(
    world: World, setup: dict[str, Any]
) -> None:
    ws = setup["ws"]
    creds = {"email": "password-sessions@example.org", "password": "old-password-12"}
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/members", json={**creds, "role": "viewer"}
        )
    )
    link = await _magic_link(world, creds["email"])
    async with _browser(world) as own, _browser(world) as stolen:
        for browser in (own, stolen):
            ok(await browser.post("/api/v1/auth/login", json=creds))
        ok(
            await own.post(
                "/api/v1/auth/password",
                json={"current_password": creds["password"], "new_password": "new-password-12"},
            )
        )
        assert (await stolen.get("/api/v1/auth/me")).status_code == 401
        assert (await stolen.get(f"/api/v1/workspaces/{ws}")).status_code == 401
        ok(await own.get("/api/v1/auth/me")), "the session that changed it stays"
    async with _browser(world) as anyone:
        consumed = await anyone.post("/api/v1/auth/magic-link/consume", json={"token": link})
        assert consumed.status_code == 401, "a link sent before the change is spent"

    # The operator's reset (padhoc-server admin create on an existing user) ends them all.
    async with _browser(world) as other:
        ok(await other.post("/api/v1/auth/login", json={**creds, "password": "new-password-12"}))
        async with world.app.state.database.session() as session:
            user = await auth_service.get_user_by_email(session, creds["email"])
            assert user is not None
            await auth_service.set_password(session, user, "reset-password-12", Actor.system("cli"))
            await session.commit()
        assert (await other.get("/api/v1/auth/me")).status_code == 401
