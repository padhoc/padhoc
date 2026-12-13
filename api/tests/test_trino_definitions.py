"""Structured questions and lists against a Trino source (ADR 0012, ADR 0013): the same members
and orders sit in PostgreSQL and behind Trino, one workspace reads both, and an agent must get
the same protected answers from either, because the same people get the same record keys
whichever dialect hashed them. Runs when ``PADHOC_TEST_TRINO=host:port`` is set."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
import pytest

from padhoc_core.definitions.lists import DEFAULT_HOLDOUT_SEED, HOLDOUT_BUCKETS
from padhoc_core.disclosure import COUNT_SPREAD, record_key

from .conftest import TEST_DB, World, _recreate
from .flows import _wait_sealed, ok

TRINO = os.environ.get("PADHOC_TEST_TRINO", "")
TWIN_DB = TEST_DB.rsplit("/", 1)[0] + "/padhoc_test_twin"
pytestmark = [
    pytest.mark.db,
    pytest.mark.skipif(not TRINO, reason="PADHOC_TEST_TRINO not set"),
]

MEMBERS = 400
K = 5  # PADHOC_K_ANONYMITY in the test settings
CATALOG = """
name: Twin club
datasets:
  - name: club_members
    grain: one row per member (email)
    purposes: [marketing, analysis]
    columns:
      - {name: member_id, type: integer, nullable: false}
      - {name: email, type: text, pii: true, nullable: false}
      - {name: country, type: text, allowed_values: [NL, BE, DE]}
      - {name: tier, type: text, allowed_values: [bronze, silver, gold]}
    relations:
      - {to: club_orders, join_on: member_id}
  - name: club_orders
    grain: one row per order
    purposes: [marketing, analysis]
    time_column: ordered_at
    columns:
      - {name: order_id, type: integer, nullable: false}
      - {name: member_id, type: integer, nullable: false}
      - {name: amount, type: number, cap: 500}
      - {name: category, type: text, allowed_values: [ticket, merchandise]}
      - {name: ordered_at, type: timestamp}
  - name: club_lines
    grain: one row per order line
    purposes: [analysis]
    row_column: line_id
    columns:
      - {name: line_id, type: integer, nullable: false}
      - {name: email, type: text, pii: true}
      - {name: amount, type: number}
      - {name: kind, type: text, allowed_values: [bar, shop]}
"""
TICKET_BUYERS = {
    "has": "club_orders",
    "where": [{"field": "category", "eq": "ticket"}],
    "within": "1y",
}
QUESTION = {
    "purpose": "analysis",
    "dataset": "club_members",
    "measures": ["people", "club_orders.amount:sum"],
    "by": ["tier", "club_orders.ordered_at:month"],
    "where": [TICKET_BUYERS],
}
# Order lines: the address is missing on two lines in five and empty on one in five (ADR 0015).
LINES = 600
LINES_QUESTION = {
    "purpose": "analysis",
    "dataset": "club_lines",
    "measures": ["people", "club_lines:count", "amount:sum"],
    "by": ["kind"],
}
LIST = {
    "where": [TICKET_BUYERS, {"field": "country", "in": ["NL", "BE"]}],
    "columns": ["tier", {"name": "spent", "sum": "club_orders.amount"}],
    "holdout": 0.1,
}


def _members() -> list[tuple[Any, ...]]:
    return [
        (
            i,
            f"member{i}@example.org",
            ("NL", "BE", "DE")[i % 3],
            ("bronze", "bronze", "silver", "silver", "gold")[i % 5],
        )
        for i in range(1, MEMBERS + 1)
    ]


def _orders() -> list[tuple[Any, ...]]:
    """One to three orders per member at noon on the 10th of one of the last three months, so
    a month bucket never depends on a time zone."""
    first = datetime.now(UTC).replace(day=1, hour=12, minute=0, second=0, microsecond=0)
    months = []
    for back in (1, 2, 3):
        day = first
        for _ in range(back):
            day = (day - timedelta(days=1)).replace(day=1)
        months.append(day.replace(day=10))
    orders = []
    for i in range(1, MEMBERS + 1):
        for j in range(1 + i % 3):
            orders.append(
                (
                    len(orders) + 1,
                    i,
                    Decimal(10 + (i * 7 + j * 13) % 90) + Decimal("0.50"),
                    "ticket" if (i + j) % 2 == 0 else "merchandise",
                    months[(i + j) % 3],
                )
            )
    return orders


def _lines() -> list[tuple[Any, ...]]:
    lines = []
    for i in range(1, LINES + 1):
        email = (None, None, "")[i % 5] if i % 5 < 3 else f"member{1 + i % 150}@example.org"
        lines.append((i, email, Decimal(5 + i % 40) + Decimal("0.25"), ("bar", "shop")[i % 2]))
    return lines


def _expected_lines() -> dict[str, tuple[int, Decimal, int, int, Decimal]]:
    """Per kind: lines, revenue, people (buyers with an address plus lines without one), and
    the most lines and the largest total one of them has."""
    cells = {}
    for kind in ("bar", "shop"):
        rows = [line for line in _lines() if line[3] == kind]
        per_buyer: dict[str, list[Decimal]] = {}
        for line_id, email, amount, _kind in rows:
            per_buyer.setdefault(email or f"line {line_id}", []).append(amount)
        cells[kind] = (
            len(rows),
            sum((row[2] for row in rows), Decimal(0)),
            len(per_buyer),
            max(len(amounts) for amounts in per_buyer.values()),
            max(sum(amounts, Decimal(0)) for amounts in per_buyer.values()),
        )
    return cells


@pytest.fixture(scope="module")
def twins() -> dict[str, Any]:
    """The same rows in a PostgreSQL database and in the lakehouse; returns the Postgres
    connection for a source."""
    members, orders, lines = _members(), _orders(), _lines()
    _recreate(TWIN_DB)
    with psycopg.connect(TWIN_DB, autocommit=True) as connection:
        connection.execute(
            "CREATE SCHEMA padhoc; "
            "CREATE TABLE padhoc.club_members (member_id integer, email text, country text, "
            "tier text); "
            "CREATE TABLE padhoc.club_orders (order_id integer, member_id integer, "
            "amount numeric(10, 2), category text, ordered_at timestamptz); "
            "CREATE TABLE padhoc.club_lines (line_id integer, email text, "
            "amount numeric(10, 2), kind text)"
        )
        with connection.cursor() as cursor:
            cursor.executemany("INSERT INTO padhoc.club_members VALUES (%s, %s, %s, %s)", members)
            cursor.executemany("INSERT INTO padhoc.club_orders VALUES (%s, %s, %s, %s, %s)", orders)
            cursor.executemany("INSERT INTO padhoc.club_lines VALUES (%s, %s, %s, %s)", lines)

    import trino

    host, port = _host_port()
    lake = trino.dbapi.connect(host=host, port=port, user="admin", catalog="lakehouse")
    cursor = lake.cursor()

    def run(statement: str) -> None:
        cursor.execute(statement)
        cursor.fetchall()

    run("CREATE SCHEMA IF NOT EXISTS lakehouse.padhoc")
    for table in ("club_members", "club_orders", "club_lines"):
        run(f"DROP TABLE IF EXISTS lakehouse.padhoc.{table}")
    run(
        "CREATE TABLE lakehouse.padhoc.club_lines "
        "(line_id integer, email varchar, amount decimal(10, 2), kind varchar)"
    )
    run(
        "INSERT INTO lakehouse.padhoc.club_lines VALUES "
        + ", ".join(
            f"({line[0]}, {'NULL' if line[1] is None else repr(line[1])}, "
            f"DECIMAL '{line[2]}', '{line[3]}')"
            for line in lines
        )
    )
    run(
        "CREATE TABLE lakehouse.padhoc.club_members "
        "(member_id integer, email varchar, country varchar, tier varchar)"
    )
    run(
        "CREATE TABLE lakehouse.padhoc.club_orders (order_id integer, member_id integer, "
        "amount decimal(10, 2), category varchar, ordered_at timestamp(6) with time zone)"
    )
    run(
        "INSERT INTO lakehouse.padhoc.club_members VALUES "
        + ", ".join(f"({m[0]}, '{m[1]}', '{m[2]}', '{m[3]}')" for m in members)
    )
    run(
        "INSERT INTO lakehouse.padhoc.club_orders VALUES "
        + ", ".join(
            f"({o[0]}, {o[1]}, DECIMAL '{o[2]}', '{o[3]}', "
            f"TIMESTAMP '{o[4].strftime('%Y-%m-%d %H:%M:%S')} UTC')"
            for o in orders
        )
    )
    lake.close()
    info = psycopg.conninfo.conninfo_to_dict(TWIN_DB)
    return {
        "host": info.get("host", "localhost"),
        "port": int(info.get("port", 5432)),
        "dbname": info["dbname"],
        "user": info.get("user", ""),
        "password": info.get("password", ""),
        "sslmode": "prefer",
    }


def _host_port() -> tuple[str, int]:
    host, _, port = TRINO.partition(":")
    return host, int(port or 8080)


def _expected() -> tuple[dict[tuple[str, str], tuple[int, Decimal]], int]:
    """Exact cells of ``QUESTION`` and the exact size of ``LIST``, computed here."""
    members = {m[0]: m for m in _members()}
    orders = _orders()
    buyers = {o[1] for o in orders if o[3] == "ticket"}
    people: dict[tuple[str, str], set[int]] = {}
    totals: dict[tuple[str, str], Decimal] = {}
    for _order_id, member, amount, _category, ordered_at in orders:
        if member not in buyers:
            continue
        cell = (members[member][3], ordered_at.strftime("%Y-%m"))
        people.setdefault(cell, set()).add(member)
        totals[cell] = totals.get(cell, Decimal(0)) + amount
    seed = f"holdout:{DEFAULT_HOLDOUT_SEED}:"
    listed = [
        m
        for m in members.values()
        if m[0] in buyers
        and m[2] in ("NL", "BE")
        and record_key(seed, m[1]) % HOLDOUT_BUCKETS >= round(0.1 * HOLDOUT_BUCKETS)
    ]
    return {cell: (len(people[cell]), totals[cell]) for cell in people}, len(listed)


async def test_definitions_answer_alike_on_trino_and_postgres(
    world: World, setup: dict[str, Any], twins: dict[str, Any]
) -> None:
    client = world.client
    ws = ok(await client.post("/api/v1/workspaces", json={"name": "Twin club"}))["id"]
    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "Twin", "slug": "twin", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs", json={"yaml": CATALOG}
        )
    )
    ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}))
    host, port = _host_port()
    for slug, connection in (
        ("twin-postgres", twins),
        (
            "twin-trino",
            {
                "type": "trino",
                "host": host,
                "port": port,
                "user": "padhoc",
                "catalog": "lakehouse",
                "http_scheme": "http",
            },
        ),
    ):
        ok(
            await client.post(
                f"/api/v1/workspaces/{ws}/sources",
                json={
                    "template_id": template["id"],
                    "name": slug,
                    "slug": slug,
                    "connection": connection,
                    "key_column": "email",
                    "key_type": "email",
                },
            )
        )
    agent = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "agent", "purposes": ["marketing", "analysis"]},
        )
    )["token"]
    cells, listed = _expected()

    async with world.agent(agent) as session:
        answers = {
            source: ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/questions", json={**QUESTION, "source_id": source}
                ),
                201,
            )
            for source in ("twin-trino", "twin-postgres")
        }
        trino_answer = answers["twin-trino"]
        assert trino_answer["columns"] == [
            "tier",
            "club_orders_ordered_at_month",
            "people",
            "club_orders_amount_sum",
        ]
        assert not trino_answer["warnings"], trino_answer["warnings"]
        assert len(trino_answer["cells"]) == len(cells) == 9
        for cell in trino_answer["cells"]:
            people, total = cells[(cell["tier"], cell["club_orders_ordered_at_month"])]
            assert people >= K and abs(cell["people"] - people) <= COUNT_SPREAD
            assert abs(cell["club_orders_amount_sum"] - float(total)) <= 3 * 100
        assert trino_answer["cells"] == answers["twin-postgres"]["cells"], (
            "the same people get the same noise in either dialect"
        )

        lines = {
            source: ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/questions",
                    json={**LINES_QUESTION, "source_id": source},
                ),
                201,
            )
            for source in ("twin-trino", "twin-postgres")
        }
        assert lines["twin-trino"]["counted_by"] == "club_lines.email, else club_lines.line_id"
        assert not lines["twin-trino"]["warnings"], lines["twin-trino"]["warnings"]
        expected_lines = _expected_lines()
        assert {cell["kind"] for cell in lines["twin-trino"]["cells"]} == set(expected_lines)
        for cell in lines["twin-trino"]["cells"]:
            count, revenue, people, most, largest = expected_lines[cell["kind"]]
            assert most > 1, "some buyers have several lines"
            assert abs(cell["people"] - people) <= COUNT_SPREAD
            assert abs(cell["club_lines_count"] - count) <= most
            assert abs(cell["amount_sum"] - float(revenue)) <= float(largest)
        assert lines["twin-trino"]["cells"] == lines["twin-postgres"]["cells"], (
            "a line without an address gets the same record key in either dialect"
        )

        previews = {
            source: ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/preview",
                    json={"source_id": source, "purpose": "marketing", "definition": LIST},
                )
            )
            for source in ("twin-trino", "twin-postgres")
        }
        estimated = previews["twin-trino"]["estimated_rows"]
        assert estimated == previews["twin-postgres"]["estimated_rows"]
        assert abs(estimated - listed) <= COUNT_SPREAD
        assert "10% held out" in previews["twin-trino"]["query"]["description"]

        sealed = {}
        for source in ("twin-trino", "twin-postgres"):
            created = ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/snapshots",
                    json={"source_id": source, "purpose": "marketing", "definition": LIST},
                ),
                202,
            )
            sealed[source] = await _wait_sealed(session, world, ws, created["id"])
    snapshot = sealed["twin-trino"]
    assert snapshot["columns"] == ["email", "tier", "spent"]
    assert snapshot["report"]["perturbed"] is True
    assert snapshot["rows"]["count"] == sealed["twin-postgres"]["rows"]["count"] == estimated
    exact = ok(await client.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}"))
    assert exact["rows"]["count"] == listed, "a person reads the exact size, holdout applied"
    twin = ok(
        await client.get(f"/api/v1/workspaces/{ws}/snapshots/{sealed['twin-postgres']['id']}")
    )
    assert twin["rows"]["count"] == listed
