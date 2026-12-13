"""The Open Audience Protocol template (examples/oap) as a source: canonical OAP tables, the
policy views with consent per purpose and channel, and the catalog's example queries run as
an agent would. With ``PADHOC_TEST_TRINO`` set, the same tables are copied into the lakehouse
behind Trino and every example query must count the same people there."""

from __future__ import annotations

import datetime as dt
import decimal
import os
from typing import Any

import psycopg
import pytest

from padhoc_core.disclosure import COUNT_SPREAD

from .conftest import ROOT, TEST_DB, World, _recreate
from .flows import _wait_sealed, err, ok

pytestmark = pytest.mark.db

OAP = ROOT / "examples" / "oap"
OAP_DB = TEST_DB.rsplit("/", 1)[0] + "/padhoc_test_oap"
TRINO = os.environ.get("PADHOC_TEST_TRINO", "")

TRINO_TABLES: dict[str, str] = {
    "profiles": "profile_id varchar, city varchar, language varchar, created_at {ts}",
    "profile_identifiers": "profile_id varchar, type varchar, value varchar, "
    "primary_identifier boolean, verified boolean, source varchar",
    "consents": "profile_id varchar, purpose varchar, status varchar, channel varchar, "
    "legal_basis varchar, recorded_at {ts}, source varchar",
    "organizations": "organization_id varchar, name varchar, type varchar",
    "places": "place_id varchar, name varchar, latitude double, longitude double",
    "events": "event_id varchar, name varchar, start_date {ts}, event_status varchar, "
    "place_id varchar, organizer_id varchar",
    "offers": "offer_id varchar, event_id varchar, name varchar, price decimal(10,2), "
    "price_currency varchar, category varchar, availability varchar",
    "orders": "order_id varchar, profile_id varchar, event_id varchar, organization_id varchar, "
    "status varchar, channel varchar, payment_method varchar, total decimal(10,2), "
    "currency varchar, created_at {ts}",
    "tickets": "ticket_id varchar, offer_id varchar, event_id varchar, profile_id varchar, "
    "order_id varchar, status varchar, total_price decimal(10,2), price_currency varchar",
    "signals": "id varchar, type varchar, occurred_at {ts}, source varchar, profile_id varchar, "
    "event_id varchar, ticket_id varchar, order_id varchar, value decimal(10,2), "
    "currency varchar, channel varchar",
}


@pytest.fixture(scope="module")
def oap_database() -> dict[str, Any]:
    _recreate(OAP_DB)
    with psycopg.connect(OAP_DB, autocommit=True) as connection:
        for name in ("01_oap_tables_postgres.sql", "02_padhoc_views.sql", "03_postgres_reader.sql"):
            connection.execute((OAP / "sql" / name).read_text("utf-8"))
    info = psycopg.conninfo.conninfo_to_dict(OAP_DB)
    return {
        "host": info.get("host", "localhost"),
        "port": int(info.get("port", 5432)),
        "dbname": info["dbname"],
        "user": "padhoc_reader",
        "password": "reader",
        "sslmode": "prefer",
    }


def test_a_withdrawal_recorded_at_the_same_moment_wins(oap_database: dict[str, Any]) -> None:
    """Profile 731 has a granted and a withdrawn marketing/email record with one timestamp."""
    with psycopg.connect(OAP_DB) as connection:
        statuses = connection.execute(
            "SELECT status FROM oap.consents WHERE profile_id = 'p-00731' "
            "AND purpose = 'marketing' AND channel = 'email'"
        ).fetchall()
        listed = connection.execute(
            "SELECT count(*) FROM padhoc.fan_email_contacts WHERE profile_id = 'p-00731'"
        ).fetchone()
    assert sorted(s for (s,) in statuses) == ["granted", "withdrawn"]
    assert listed == (0,)


async def _source(
    world: World, ws: str, template_id: str, slug: str, connection: dict[str, Any]
) -> None:
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/sources",
            json={
                "template_id": template_id,
                "name": slug,
                "slug": slug,
                "connection": connection,
                "key_column": "email",
                "key_type": "email",
                "agent_sql": True,  # the template's examples are SQL
            },
        )
    )


async def test_the_oap_template_answers_its_example_questions(
    world: World, setup: dict[str, Any], oap_database: dict[str, Any]
) -> None:
    client = world.client
    ws = ok(await client.post("/api/v1/workspaces", json={"name": "OAP venue"}))["id"]
    ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/purposes",
            json={"slug": "advertising", "name": "Advertising"},
        )
    )
    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "OAP", "slug": "oap", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs",
            json={"yaml": (OAP / "catalog.yaml").read_text("utf-8")},
        )
    )
    ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}))
    await _source(world, ws, template["id"], "oap-postgres", oap_database)
    if TRINO:
        _copy_to_trino(oap_database)
        host, _, port = TRINO.partition(":")
        await _source(
            world,
            ws,
            template["id"],
            "oap-trino",
            {
                "type": "trino",
                "host": host,
                "port": int(port or 8080),
                "user": "padhoc",
                "catalog": "lakehouse",
                "http_scheme": "http",
            },
        )
    agent = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "agent", "purposes": ["marketing", "advertising"]},
        )
    )["token"]

    async with world.agent(agent) as session:
        described = ok(await session.get(f"/api/v1/workspaces/{ws}/sources/oap-postgres/describe"))
        assert {s["slug"] for s in described["catalog"]["segments"]} >= {
            "active_fan",
            "lapsed_member",
            "abandoned_checkout",
        }
        counts: dict[str, dict[str, int]] = {}
        for example in described["catalog"]["example_queries"]:
            for source in ["oap-postgres", *(["oap-trino"] if TRINO else [])]:
                preview = ok(
                    await session.post(
                        f"/api/v1/workspaces/{ws}/preview",
                        json={
                            "source_id": source,
                            "query": example["query"],
                            "purpose": example["purpose"],
                        },
                    )
                )
                assert preview["estimated_rows"], (source, example["name"])
                counts.setdefault(example["name"], {})[source] = preview["estimated_rows"]
        if TRINO:
            differing = {name: c for name, c in counts.items() if len(set(c.values())) != 1}
            assert not differing, differing

        body = err(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "oap-postgres",
                    "query": "SELECT email FROM fan_ads_contacts",
                    "purpose": "marketing",
                },
            ),
            422,
            "query_rejected",
        )
        assert body["details"]["problems"][0]["code"] == "purpose_not_allowed"

        created = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "oap-postgres",
                    "query": "SELECT email, city FROM fan_email_contacts "
                    "WHERE {{segment:lapsed_member}} AND {{segment:active_fan}}",
                    "purpose": "marketing",
                },
            ),
            202,
        )
        snapshot = await _wait_sealed(session, world, ws, created["id"])
    # A preview's count is perturbed (ADR 0013); the sealed snapshot's is exact.
    previewed = counts["Lapsed members who still come"]["oap-postgres"]
    assert abs(snapshot["rows"]["count"] - previewed) <= COUNT_SPREAD


# --- copying the canonical tables into the lakehouse ---------------------------------------------


def _copy_to_trino(postgres: dict[str, Any]) -> None:
    import trino

    host, _, port = TRINO.partition(":")
    lake = trino.dbapi.connect(host=host, port=int(port or 8080), user="admin", catalog="lakehouse")
    cursor = lake.cursor()

    def run(statement: str) -> None:
        cursor.execute(statement)
        cursor.fetchall()

    for view in (
        "fan_email_contacts",
        "fan_ads_contacts",
        "fan_service_contacts",
        "fan_event_attendance",
    ):
        run(f"DROP VIEW IF EXISTS padhoc.{view}")
    run("CREATE SCHEMA IF NOT EXISTS oap")
    with psycopg.connect(OAP_DB) as source:
        for table, columns in TRINO_TABLES.items():
            run(f"DROP TABLE IF EXISTS oap.{table}")
            run(f"CREATE TABLE oap.{table} ({columns.format(ts='timestamp(6) with time zone')})")
            rows = source.execute(f"SELECT * FROM oap.{table}").fetchall()
            for start in range(0, len(rows), 2000):
                values = ", ".join(
                    "(" + ", ".join(_literal(v) for v in row) + ")"
                    for row in rows[start : start + 2000]
                )
                run(f"INSERT INTO oap.{table} VALUES {values}")
    views = (OAP / "sql" / "02_padhoc_views.sql").read_text("utf-8")
    for statement in views.split(";\n"):
        if statement.strip() and not all(
            line.strip().startswith("--") or not line.strip() for line in statement.splitlines()
        ):
            run(statement)
    lake.close()


def _literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dt.datetime):
        return f"TIMESTAMP '{value.astimezone(dt.UTC).strftime('%Y-%m-%d %H:%M:%S.%f')} UTC'"
    if isinstance(value, decimal.Decimal):
        return f"DECIMAL '{value}'"
    if isinstance(value, int | float):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"
