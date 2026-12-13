"""A Trino source through the API (ADR 0012): connection test, catalog, preview and a sealed
snapshot, the same flow as PostgreSQL. Runs when ``PADHOC_TEST_TRINO=host:port`` is set."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

import pytest

from padhoc_core.disclosure import COUNT_SPREAD

from .conftest import World
from .flows import _wait_sealed, ok

TRINO = os.environ.get("PADHOC_TEST_TRINO", "")
TODAY = datetime.now(UTC).date()  # :asof is now, in UTC
pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(not TRINO, reason="PADHOC_TEST_TRINO not set"),
]

CATALOG = """
name: Lakehouse
datasets:
  - name: api_contacts
    grain: one row per fan (email)
    purposes: [marketing]
    columns:
      - {name: email, pii: true}
      - {name: tier, allowed_values: [bronze, silver, gold]}
      - {name: signed_up, type: date}
segments:
  - slug: recent
    definition: "signed_up >= CAST(:asof AS DATE) - INTERVAL '30' DAY"
"""


def _host_port() -> tuple[str, int]:
    host, _, port = TRINO.partition(":")
    return host, int(port or 8080)


@pytest.fixture(scope="module")
def lakehouse_view() -> None:
    import trino

    host, port = _host_port()
    connection = trino.dbapi.connect(host=host, port=port, user="admin", catalog="lakehouse")
    cursor = connection.cursor()
    rows = ", ".join(
        f"('member{i}@example.org', '{('bronze', 'silver', 'gold')[i % 3]}', "
        f"DATE '{TODAY.isoformat()}' - INTERVAL '{i}' DAY, {str(i % 4 != 0).lower()})"
        for i in range(1, 121)
    )
    for statement in (
        "CREATE SCHEMA IF NOT EXISTS lakehouse.raw",
        "CREATE SCHEMA IF NOT EXISTS lakehouse.padhoc",
        "DROP VIEW IF EXISTS lakehouse.padhoc.api_contacts",
        "DROP TABLE IF EXISTS lakehouse.raw.api_members",
        "CREATE TABLE lakehouse.raw.api_members "
        "(email varchar, tier varchar, signed_up date, consent boolean)",
        f"INSERT INTO lakehouse.raw.api_members VALUES {rows}",
        "CREATE VIEW lakehouse.padhoc.api_contacts SECURITY DEFINER AS "
        "SELECT email, tier, signed_up FROM lakehouse.raw.api_members WHERE consent",
    ):
        cursor.execute(statement)
        cursor.fetchall()
    connection.close()


async def test_a_trino_source_works_like_postgres(
    world: World, setup: dict[str, Any], lakehouse_view: None
) -> None:
    client = world.client
    host, port = _host_port()
    connection = {
        "type": "trino",
        "host": host,
        "port": port,
        "user": "padhoc",
        "catalog": "lakehouse",
        "http_scheme": "http",
    }
    ws = ok(await client.post("/api/v1/workspaces", json={"name": "Lakehouse club"}))["id"]
    probe = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/sources/test-connection", json={"connection": connection}
        )
    )
    assert probe["has_padhoc_schema"] and probe["transaction_read_only"]
    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "Lakehouse", "slug": "lakehouse", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs", json={"yaml": CATALOG}
        )
    )
    ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}))
    source = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/sources",
            json={
                "template_id": template["id"],
                "name": "Lakehouse",
                "slug": "lakehouse",
                "connection": connection,
                "key_column": "email",
                "key_type": "email",
                "agent_sql": True,
            },
        )
    )
    assert source["type"] == "trino" and source["connection"]["catalog"] == "lakehouse"
    agent = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "agent", "purposes": ["marketing"]},
        )
    )["token"]

    query = "SELECT email, tier FROM api_contacts WHERE {{segment:recent}}"
    expected = sum(1 for i in range(1, 121) if i % 4 != 0 and i <= 30)
    async with world.agent(agent) as client_agent:
        preview = ok(
            await client_agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "lakehouse", "query": query, "purpose": "marketing"},
            )
        )
        assert abs(preview["estimated_rows"] - expected) <= COUNT_SPREAD
        assert (
            "CAST('2026-" in preview["query"]["resolved"]
            and "INTERVAL '30' DAY" in (preview["query"]["resolved"])
        )
        created = ok(
            await client_agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "lakehouse", "query": query, "purpose": "marketing"},
            ),
            202,
        )
        snapshot = await _wait_sealed(client_agent, world, ws, created["id"])
    # The same people as the preview's SQL count, hashed the same way in Trino and in Python:
    # the token sees the same perturbed number. A person sees the exact one.
    assert snapshot["rows"]["count"] == preview["estimated_rows"]
    detail = ok(
        await client.get(
            f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}?include_manifest=true"
        )
    )
    assert detail["manifest"]["source"]["type"] == "trino"
    assert detail["rows"]["count"] == expected
