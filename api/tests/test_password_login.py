"""Anyone can try a password. Argon2 ran on the event loop, so a few wrong passwords a second
for one known address stalled every request on the instance; it ran only for addresses with a
password account, so the time taken told which those were; and nothing limited the attempts,
whose audit rows rolled back with the refusal."""

from __future__ import annotations

import threading
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update

from padhoc_core import crypto
from padhoc_core.db.models import AuditEvent
from padhoc_core.services import logins

from .conftest import World
from .flows import ok

pytestmark = pytest.mark.db


def _browser(world: World) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=world.app), base_url="http://test")


async def _member(world: World, ws: str, email: str) -> dict[str, str]:
    creds = {"email": email, "password": "right-password-12"}
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/members", json={**creds, "role": "viewer"}
        )
    )
    return creds


async def _login(world: World, email: str, password: str) -> httpx.Response:
    async with _browser(world) as browser:
        return await browser.post("/api/v1/auth/login", json={"email": email, "password": password})


async def test_every_attempt_checks_one_hash_off_the_event_loop(
    world: World, setup: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    creds = await _member(world, setup["ws"], "login-cost@example.org")
    threads: list[int] = []
    real = crypto.verify_password

    def recording(password_hash: str, password: str) -> bool:
        threads.append(threading.get_ident())
        return real(password_hash, password)

    monkeypatch.setattr(crypto, "verify_password", recording)
    answers = [
        await _login(world, creds["email"], "wrong-password-12"),
        await _login(world, "nobody-here@example.org", "wrong-password-12"),
    ]
    assert [a.status_code for a in answers] == [401, 401]
    assert answers[0].json() == answers[1].json(), "a known and an unknown address read alike"
    assert len(threads) == 2, "the unknown address costs a hash too"
    assert threading.get_ident() not in threads, "argon2 ran on the event loop"
    assert (await _login(world, **creds)).status_code == 200


async def test_wrong_passwords_pause_password_sign_in_for_the_account(
    world: World, setup: dict[str, Any]
) -> None:
    creds = await _member(world, setup["ws"], "login-guess@example.org")
    other = await _member(world, setup["ws"], "login-other@example.org")
    for _ in range(logins.FAILED_LOGIN_LIMIT):
        assert (await _login(world, creds["email"], "guess-password-12")).status_code == 401
    paused = await _login(world, **creds)
    assert paused.status_code == 401, "the right password after the limit is refused too"
    assert paused.json() == (await _login(world, "no-one@example.org", "x" * 12)).json()
    assert (await _login(world, **other)).status_code == 200, "other accounts are not paused"

    async with world.app.state.database.session() as session:
        rows = (
            await session.execute(
                select(AuditEvent)
                .where(
                    AuditEvent.action == "login.failed",
                    AuditEvent.actor_label == creds["email"],
                )
                .order_by(AuditEvent.id)
            )
        ).scalars()
        failures = list(rows)
        assert len(failures) == logins.FAILED_LOGIN_LIMIT + 1, "refused attempts stay audited"
        assert failures[-1].details == {"paused": True}
        # The window passes.
        await session.execute(
            update(AuditEvent)
            .where(AuditEvent.id.in_([row.id for row in failures]))
            .values(at=AuditEvent.at - logins.FAILED_LOGIN_WINDOW - timedelta(minutes=1))
        )
        await session.commit()
    assert (await _login(world, **creds)).status_code == 200
