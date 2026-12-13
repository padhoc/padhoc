"""Source passwords are write-only. A PATCH without a password kept the stored one, whatever the
new host, port, sslmode or options, so whoever may manage a source (an admin token too) could
point it at a server of their own and have the next connection test hand it the password. The
settings that say where the password goes now change only together with it."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import World
from .flows import demo_workspace, err, ok

pytestmark = pytest.mark.db


async def test_a_new_address_needs_the_password_again(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "source passwords")
    source = f"/api/v1/workspaces/{demo['ws']}/sources/demo-club"
    client = world.client
    kept = {key: value for key, value in demo_connection.items() if key != "password"}
    for change, fields in (
        ({"host": "collector.invalid"}, ["host"]),
        ({"port": 6543}, ["port"]),
        ({"sslmode": "disable"}, ["sslmode"]),
        ({"options": {"require_auth": "password"}}, ["options"]),
        ({"host": "collector.invalid", "sslmode": "disable"}, ["host", "sslmode"]),
    ):
        refused = err(
            await client.patch(source, json={"connection": {**kept, **change}}),
            422,
            "validation_failed",
        )
        assert refused["details"] == {"fields": fields}
    # The source still reaches its own server with its own password.
    assert ok(await client.post(f"{source}/test", json={}))["ok"]
    # Settings that do not move the password change without it, and it stays.
    ok(await client.patch(source, json={"connection": {**kept, "dbname": "elsewhere"}}))
    ok(await client.patch(source, json={"connection": {**kept}}))
    assert ok(await client.post(f"{source}/test", json={}))["ok"]
    # The address changes together with the password.
    moved = ok(
        await client.patch(
            source,
            json={"connection": {**kept, "host": "collector.invalid", "password": "other"}},
        )
    )
    assert moved["connection"]["host"] == "collector.invalid"


async def test_a_trino_source_keeps_its_password_on_its_own_server(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    demo = await demo_workspace(world, demo_connection, "trino passwords")
    base = f"/api/v1/workspaces/{demo['ws']}"
    template = ok(await world.client.get(f"{base}/templates"))["items"][0]["id"]
    trino = {
        "type": "trino",
        "host": "trino.invalid",
        "port": 443,
        "user": "padhoc",
        "catalog": "lakehouse",
    }
    ok(
        await world.client.post(
            f"{base}/sources",
            json={
                "template_id": template,
                "name": "Lakehouse",
                "slug": "lakehouse",
                "connection": {**trino, "password": "dummy-trino-password"},
                "key_column": "email",
                "key_type": "email",
            },
        )
    )
    source = f"{base}/sources/lakehouse"
    for change, fields in (
        ({"host": "collector.invalid"}, ["host"]),
        ({"verify_tls": False}, ["verify_tls"]),
        ({"http_scheme": "http"}, ["http_scheme"]),
    ):
        refused = err(
            await world.client.patch(source, json={"connection": {**trino, **change}}),
            422,
            "validation_failed",
        )
        assert refused["details"] == {"fields": fields}
    changed = ok(
        await world.client.patch(source, json={"connection": {**trino, "catalog": "other"}})
    )
    assert changed["connection"]["catalog"] == "other"
    assert changed["connection"]["verify_tls"] is True
