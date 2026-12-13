"""A self-made owner (any invited account can create a workspace) used test-connection to make
the API connect to hosts inside the deployment: Padhoc's own metadata database above all, with
the quickstart's credentials. Those targets are refused before any connection is made."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import TEST_DB, World
from .flows import err, ok

pytestmark = pytest.mark.db


async def test_test_connection_refuses_padhocs_own_database(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    ws = ok(await world.client.post("/api/v1/workspaces", json={"name": "targets"}))["id"]
    probe = f"/api/v1/workspaces/{ws}/sources/test-connection"
    own_db = TEST_DB.rsplit("/", 1)[1]
    for connection in (
        {**demo_connection, "dbname": own_db},
        {**demo_connection, "host": "169.254.169.254"},
    ):
        err(
            await world.client.post(probe, json={"connection": connection}),
            422,
            "source_target_not_allowed",
        )
    assert ok(await world.client.post(probe, json={"connection": demo_connection}))["ok"]


async def test_libpq_file_keywords_are_refused_before_any_connection(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    """A self-made owner gave a source a passfile with no password, and libpq on the Padhoc
    host read it and logged in with it. Extra options are now an allowlist of how the
    connection behaves, checked when the connection is entered."""
    ws = ok(await world.client.post("/api/v1/workspaces", json={"name": "libpq"}))["id"]
    probe = f"/api/v1/workspaces/{ws}/sources/test-connection"
    without_password = {key: value for key, value in demo_connection.items() if key != "password"}
    for options in (
        {"passfile": "/tmp/pgpass"},
        {"service": "anything"},
        {"sslkeylogfile": "/tmp/keylog.txt"},
        {"sslcert": "/tmp/client.crt", "sslkey": "/tmp/client.key"},
        {"sslmode": "disable"},
    ):
        err(
            await world.client.post(
                probe, json={"connection": {**without_password, "options": options}}
            ),
            422,
            "connection_option_not_allowed",
        )
    allowed = {**demo_connection, "options": {"keepalives": "1"}}
    assert ok(await world.client.post(probe, json={"connection": allowed}))["ok"]
