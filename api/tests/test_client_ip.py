"""PADHOC_CLIENT_IP_HEADER: the client's address comes from the header the platform's edge sets."""

from __future__ import annotations

from typing import Any

from padhoc_api.client_ip import ClientIPFromHeader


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
