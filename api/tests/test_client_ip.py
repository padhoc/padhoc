"""PADHOC_CLIENT_IP_HEADER: the client's address comes from the header the platform's edge sets,
never from an X-Forwarded-For the client sends itself."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import text

from padhoc_api.client_ip import ClientIPFromHeader, ForwardedProto

from .conftest import World
from .flows import ok

OWNER = {"email": "Owner@Example.org", "password": "correct-horse-battery"}


async def _client_seen(header: str, headers: list[tuple[bytes, bytes]]) -> Any:
    seen: dict[str, Any] = {}

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen["client"] = scope["client"]

    scope = {"type": "http", "headers": headers, "client": ("10.0.0.1", 4242)}
    await ClientIPFromHeader(app, header)(scope, None, None)  # type: ignore[arg-type]
    return seen["client"]


async def test_the_edge_header_names_the_client() -> None:
    headers = [(b"do-connecting-ip", b"203.0.113.7")]
    assert await _client_seen("DO-Connecting-IP", headers) == ("203.0.113.7", 4242)


async def test_the_first_address_of_a_list_counts() -> None:
    headers = [(b"cf-connecting-ip", b"203.0.113.8, 10.0.0.2")]
    assert await _client_seen("cf-connecting-ip", headers) == ("203.0.113.8", 4242)


async def test_without_the_header_the_peer_stays() -> None:
    headers = [(b"x-forwarded-for", b"203.0.113.9")]
    assert await _client_seen("cf-connecting-ip", headers) == ("10.0.0.1", 4242)


async def test_the_scheme_comes_from_the_edge_and_the_address_does_not() -> None:
    seen: dict[str, Any] = {}

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen.update(scheme=scope["scheme"], client=scope["client"])

    headers = [(b"x-forwarded-proto", b"https"), (b"x-forwarded-for", b"198.51.100.77")]
    scope = {"type": "http", "scheme": "http", "headers": headers, "client": ("10.0.0.1", 1)}
    await ForwardedProto(app)(scope, None, None)  # type: ignore[arg-type]
    assert seen == {"scheme": "https", "client": ("10.0.0.1", 1)}
    scope["headers"] = [(b"x-forwarded-proto", b"gopher")]
    await ForwardedProto(app)(scope, None, None)  # type: ignore[arg-type]
    assert seen["scheme"] == "http"


def test_uvicorn_takes_x_forwarded_for_only_from_loopback_proxies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """serve() used forwarded_allow_ips='*': uvicorn then put any peer's X-Forwarded-For in the
    connection address. It now leaves it to uvicorn's default (or FORWARDED_ALLOW_IPS)."""
    import uvicorn
    from click.testing import CliRunner

    import padhoc_api.cli as cli

    captured: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: captured.update(kwargs))
    result = CliRunner().invoke(cli.main, ["serve", "--no-migrate"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    assert captured["proxy_headers"] is True
    assert captured.get("forwarded_allow_ips") in (None, "127.0.0.1", "127.0.0.1,::1")


@pytest.mark.db
async def test_a_client_cannot_choose_the_address_its_actions_are_recorded_under(
    world: World, setup: dict[str, Any]
) -> None:
    """With the edge header set, a member who added X-Forwarded-For had that address recorded on
    its audit events and its new session instead of the edge's."""
    from padhoc_api.app import create_app

    settings = world.app.state.settings.model_copy(update={"client_ip_header": "cf-connecting-ip"})
    app = create_app(
        settings=settings, database=world.app.state.database, storage=world.storage, jobs=world.jobs
    )
    for name in ("settings", "database", "storage", "jobs", "mcp"):
        if hasattr(world.app.state, name):
            setattr(app.state, name, getattr(world.app.state, name))
    app.state.settings = settings
    edge = {"cf-connecting-ip": "203.0.113.5"}
    spoofed = {**edge, "X-Forwarded-For": "198.51.100.77"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        ok(await client.post("/api/v1/auth/login", json=OWNER, headers=spoofed))
        ok(
            await client.post(
                f"/api/v1/workspaces/{setup['ws']}/purposes",
                json={"slug": "spoofed-ip", "name": "Spoofed"},
                headers=spoofed,
            )
        )
    async with world.app.state.database.session() as session:
        event_ip = (
            await session.execute(
                text(
                    "SELECT ip FROM audit_log WHERE action = 'purpose.created' "
                    "ORDER BY at DESC LIMIT 1"
                )
            )
        ).scalar_one()
        session_ip = (
            await session.execute(text("SELECT ip FROM sessions ORDER BY created_at DESC LIMIT 1"))
        ).scalar_one()
    assert event_ip == "203.0.113.5"
    assert session_ip == "203.0.113.5"
