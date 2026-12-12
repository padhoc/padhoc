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
        {**demo_connection, "options": {"passfile": "/etc/passwd"}},
    ):
        err(
            await world.client.post(probe, json={"connection": connection}),
            422,
            "source_target_not_allowed",
        )
    assert ok(await world.client.post(probe, json={"connection": demo_connection}))["ok"]
