"""Accounts a workspace manager made. Any account can create a workspace and so manage one, and
could make an account there, with a password of its choosing, for an address that had none:
when another workspace later added that address, the maker logged in to it with the role given.
Such an account is attached to another workspace only after its owner signed in with an
e-mailed link, which also ends the maker's password and sessions."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from padhoc_core.config import get_settings
from padhoc_core.services import auth as auth_service

from .conftest import World
from .flows import err, ok

pytestmark = pytest.mark.db

VICTIM = "provisioned-victim@example.org"


def _browser(world: World) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=world.app), base_url="http://test")


async def test_a_made_account_joins_another_workspace_once_its_owner_confirms(
    world: World, setup: dict[str, Any]
) -> None:
    ws, owner = setup["ws"], world.client
    viewer = {"email": "provisioning-viewer@example.org", "password": "viewer-password-1"}
    ok(await owner.post(f"/api/v1/workspaces/{ws}/members", json={**viewer, "role": "viewer"}))
    async with _browser(world) as maker:
        ok(await maker.post("/api/v1/auth/login", json=viewer))
        side = ok(await maker.post("/api/v1/workspaces", json={"name": "side"}))["id"]
        made = {"email": VICTIM, "password": "chosen-by-maker-1"}
        ok(await maker.post(f"/api/v1/workspaces/{side}/members", json={**made, "role": "viewer"}))
    async with _browser(world) as intruder:
        ok(await intruder.post("/api/v1/auth/login", json=made))
        # The real workspace adds the address: refused while its owner has not confirmed it.
        err(
            await owner.post(
                f"/api/v1/workspaces/{ws}/members", json={"email": VICTIM, "role": "approver"}
            ),
            409,
            "account_unconfirmed",
        )
        # The owner of the address signs in with an e-mailed link.
        async with world.app.state.database.session() as session:
            user = await auth_service.get_user_by_email(session, VICTIM)
            assert user is not None
            link = await auth_service.create_magic_link(session, get_settings(), user)
            await session.commit()
        async with _browser(world) as rightful:
            ok(await rightful.post("/api/v1/auth/magic-link/consume", json={"token": link}))
            assert (await intruder.get("/api/v1/auth/me")).status_code == 401
            assert (await intruder.post("/api/v1/auth/login", json=made)).status_code == 401
            added = ok(
                await owner.post(
                    f"/api/v1/workspaces/{ws}/members", json={"email": VICTIM, "role": "approver"}
                )
            )
            assert added["created"] is False
            assert ok(await rightful.get(f"/api/v1/workspaces/{ws}"))["role"] == "approver"
