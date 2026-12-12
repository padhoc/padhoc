"""Sign-in links by e-mail. The request sent the e-mail itself, for every request, only for
known addresses and inside the request's database transaction: unthrottled mail to a member, a
held connection during the send, and an answer that differed (in time, and in status when the
provider failed) between a member and a stranger. It now queues one link per account at a time,
and the worker sends at most one a minute and five an hour."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from padhoc_api.deps import settings_dep
from padhoc_core.config import get_settings
from padhoc_core.notify import email as email_module

from .conftest import World
from .flows import ok

pytestmark = pytest.mark.db


class _Outbox:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def send(self, *, to: str, subject: str, text: str) -> None:
        if self.fail:
            raise RuntimeError("the mail provider is down")
        self.sent.append((to, text))


def _anonymous(world: World) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=world.app), base_url="http://test")


async def test_links_are_queued_throttled_and_alike_for_strangers(
    world: World, setup: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    member = "magic-member@example.org"
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{setup['ws']}/members", json={"email": member, "role": "viewer"}
        )
    )
    settings = get_settings().model_copy(update={"resend_api_key": SecretStr("re_dummy")})
    world.app.dependency_overrides[settings_dep] = lambda: settings
    mail = _Outbox(fail=True)
    monkeypatch.setattr(email_module, "sender_from_settings", lambda _settings: mail)
    try:
        async with _anonymous(world) as anyone:
            # The provider is down: a member and a stranger get the same answer.
            for address in (member, "stranger@example.org"):
                answer = await anyone.post("/api/v1/auth/magic-link", json={"email": address})
                assert answer.status_code == 200 and answer.json() == {"ok": True}
            await world.drain()
            mail.fail = False
            # Ten requests in a row make one e-mail: one waits at a time, then the cooldown.
            for _ in range(10):
                ok(await anyone.post("/api/v1/auth/magic-link", json={"email": member}))
            await world.drain()
            for _ in range(3):
                ok(await anyone.post("/api/v1/auth/magic-link", json={"email": member}))
                await world.drain()
    finally:
        world.app.dependency_overrides.pop(settings_dep, None)
    assert [to for to, _ in mail.sent] == [], "the first link was made; its e-mail failed"

    # A minute later the next link goes out and works.
    async with world.app.state.database.session() as session:
        from sqlalchemy import text

        await session.execute(
            text(
                "UPDATE magic_links SET created_at = created_at - interval '2 minutes' "
                "WHERE user_id = (SELECT id FROM users WHERE email = :e)"
            ),
            {"e": member},
        )
        await session.commit()
    world.app.dependency_overrides[settings_dep] = lambda: settings
    try:
        async with _anonymous(world) as anyone:
            ok(await anyone.post("/api/v1/auth/magic-link", json={"email": member}))
            await world.drain()
    finally:
        world.app.dependency_overrides.pop(settings_dep, None)
    assert [to for to, _ in mail.sent] == [member]
    token = mail.sent[0][1].split("token=", 1)[1].split()[0]
    async with _anonymous(world) as browser:
        ok(await browser.post("/api/v1/auth/magic-link/consume", json={"token": token}))
        assert ok(await browser.get("/api/v1/auth/me"))["user"]["email"] == member
