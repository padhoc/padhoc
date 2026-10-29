"""The Trino adapter against a real Trino (ADR 0012): a read-only user that sees only the views
schema, a validated query in Trino SQL, and a sealed snapshot at the end. Runs when
``PADHOC_TEST_TRINO=host:port`` points at ``deploy/docker-compose.trino.yml``."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from padhoc import verify_signature
from padhoc_core.adapters.trino import TrinoAdapter, TrinoConnection
from padhoc_core.catalog.schema import Catalog
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.errors import SourceUnavailable
from padhoc_core.sealing import SealInput, seal
from padhoc_core.sqlcheck import validate_query
from padhoc_core.storage import MemoryStorage

TRINO = os.environ.get("PADHOC_TEST_TRINO", "")
pytestmark = pytest.mark.skipif(not TRINO, reason="PADHOC_TEST_TRINO not set")

ASOF = datetime(2026, 10, 30, 9, 0, tzinfo=UTC)
FANS = 300


def _connection(user: str) -> TrinoConnection:
    host, _, port = TRINO.partition(":")
    return TrinoConnection(
        host=host, port=int(port or 8080), user=user, catalog="lakehouse", http_scheme="http"
    )


def _fan(i: int) -> tuple[Any, ...]:
    return (
        i,
        f"fan{i}@example.org",
        f"Fan{i}",
        "NL" if i % 3 else "BE",
        ("bronze", "silver", "gold")[i % 3],
        i % 5 != 0,
        ASOF - timedelta(days=i * 3),
    )


@pytest.fixture(scope="module")
def lakehouse() -> None:
    """Raw tables and a policy view, created by the platform team's admin user."""
    import trino

    connection = trino.dbapi.connect(**_admin_args())
    cursor = connection.cursor()
    for statement in (
        "DROP VIEW IF EXISTS lakehouse.padhoc.marketing_contacts",
        "DROP TABLE IF EXISTS lakehouse.raw.fans",
        "CREATE SCHEMA IF NOT EXISTS lakehouse.raw",
        "CREATE SCHEMA IF NOT EXISTS lakehouse.padhoc",
        "CREATE TABLE lakehouse.raw.fans (fan_id bigint, email varchar, first_name varchar, "
        "country varchar, tier varchar, consent boolean, "
        "last_event_at timestamp(6) with time zone)",
    ):
        cursor.execute(statement)
        cursor.fetchall()
    values = ", ".join(
        f"({f[0]}, '{f[1]}', '{f[2]}', '{f[3]}', '{f[4]}', {str(f[5]).lower()}, "
        f"TIMESTAMP '{f[6].strftime('%Y-%m-%d %H:%M:%S')} UTC')"
        for f in (_fan(i) for i in range(1, FANS + 1))
    )
    cursor.execute(f"INSERT INTO lakehouse.raw.fans VALUES {values}")
    cursor.fetchall()
    cursor.execute(
        "CREATE VIEW lakehouse.padhoc.marketing_contacts "
        "COMMENT 'One row per fan with marketing consent' SECURITY DEFINER AS "
        "SELECT fan_id, email, first_name, country, tier, last_event_at "
        "FROM lakehouse.raw.fans WHERE consent"
    )
    cursor.fetchall()
    connection.close()


def _admin_args() -> dict[str, Any]:
    host, _, port = TRINO.partition(":")
    return {"host": host, "port": int(port or 8080), "user": "admin", "catalog": "lakehouse"}


def test_the_reader_sees_only_the_views(lakehouse: None) -> None:
    adapter = TrinoAdapter(connection=_connection("padhoc"))
    probe = adapter.test()
    assert probe["has_padhoc_schema"] is True
    assert probe["can_write_temp"] is False and probe["transaction_read_only"] is True
    with pytest.raises(SourceUnavailable) as excinfo:
        adapter.sample("SELECT * FROM raw.fans", 1)
    assert excinfo.value.code == "query_failed"

    draft = adapter.introspect("padhoc")
    dataset = draft.dataset("marketing_contacts")
    assert dataset is not None and dataset.description == "One row per fan with marketing consent"
    column = dataset.column("email")
    assert column is not None and column.pii is True and column.type == "text"
    timestamp = dataset.column("last_event_at")
    assert timestamp is not None and timestamp.type == "timestamp"


def test_a_trino_query_seals_into_a_snapshot(lakehouse: None, keyring: WorkspaceKeyring) -> None:
    adapter = TrinoAdapter(connection=_connection("padhoc"))
    catalog = Catalog.model_validate(
        {
            **adapter.introspect("padhoc").model_dump(),
            "segments": [
                {
                    "slug": "active_fan",
                    "definition": "last_event_at >= :asof - INTERVAL '365' DAY",
                }
            ],
        }
    )
    for dataset in catalog.datasets:
        dataset.purposes = ["marketing"]
    validated = validate_query(
        "SELECT email, first_name, tier FROM marketing_contacts "
        "WHERE {{segment:active_fan}} AND country = 'NL'",
        catalog=catalog,
        views_schema="padhoc",
        purpose="marketing",
        key_column="email",
        key_type="email",
        asof=ASOF,
        dialect="trino",
    )
    expected = [
        f
        for f in (_fan(i) for i in range(1, FANS + 1))
        if f[5] and f[3] == "NL" and f[6] >= ASOF - timedelta(days=365)
    ]
    assert adapter.count(validated.resolved) == len(expected) > 0
    columns, rows = adapter.sample(validated.resolved, 5)
    assert [c.name for c in columns] == ["email", "first_name", "tier"] and len(rows) == 5

    storage = MemoryStorage()
    result = seal(
        adapter.stream(validated.resolved, 40),
        spec=SealInput(
            snapshot_id="00000000-0000-4000-8000-0000000000aa",
            snapshot_number=1,
            workspace_id="00000000-0000-4000-8000-000000000001",
            parent_id=None,
            derivation=None,
            created_at=ASOF,
            asof=ASOF,
            source={
                "id": "lakehouse",
                "slug": "lakehouse",
                "type": "trino",
                "query_language": "sql",
                "adapter_version": "1",
            },
            catalog_ref={"template": "lakehouse", "version": 1},
            catalog=catalog,
            purpose="marketing",
            query_text=validated.original,
            resolved_query=validated.resolved,
            query_sha256=validated.sha256,
            key_column="email",
            key_type="email",
            default_country=None,
            ttl_days=7,
            expires_at=ASOF + timedelta(days=7),
            sensitive_columns=validated.sensitive_columns,
            k_anonymity=5,
            chunk_rows=40,
            part_rows=1000,
        ),
        storage=storage,
        keyring=keyring,
    )
    assert result.row_count == len(expected)
    assert result.manifest["source"]["type"] == "trino"
    assert "first_name" not in result.report["distributions"], "PII stays masked"
    verify_signature(result.manifest, result.signature, public_key=keyring.public_key_b64)
