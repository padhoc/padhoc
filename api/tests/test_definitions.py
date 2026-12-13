"""Structured questions and lists (ADR 0013), end to end: an agent asks for protected totals,
builds the list from the same conditions, cites its questions when it asks for a delivery, and
proposes a segment an admin publishes. A new source takes no agent SQL."""

from __future__ import annotations

from typing import Any

import httpx
import psycopg
import pytest
import yaml

from padhoc_core.disclosure import COUNT_SPREAD

from .conftest import World
from .flows import CATALOG_YAML, _wait_sealed, demo_workspace, err, ok

pytestmark = pytest.mark.db

ACTIVE_NL_BE = [{"segment": "active_fan"}, {"field": "country", "in": ["NL", "BE"]}]
K = 5  # PADHOC_K_ANONYMITY in the test settings


def truth(databases: dict[str, str], sql: str) -> list[tuple[Any, ...]]:
    """Exact answers straight from the demo database, to check what the agent was told."""
    with psycopg.connect(databases["demo"]) as connection:
        return list(connection.execute(sql).fetchall())


@pytest.fixture(scope="module")
async def club(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    created = await demo_workspace(
        world,
        demo_connection,
        "Definitions club",
        agent_sql=False,
        purposes=["marketing", "analysis"],
    )
    ws = created["ws"]
    created["pull"] = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Pull", "slug": "pull", "type": "pull", "config": {}},
        )
    )
    return created


def agent(world: World, club: dict[str, Any]) -> httpx.AsyncClient:
    return world.agent(club["agent"])


async def test_people_can_read_what_an_agent_is_told(world: World, club: dict[str, Any]) -> None:
    path = f"/api/v1/workspaces/{club['ws']}/sources/demo-club/describe"
    as_person = ok(await world.client.get(path))
    as_agent = ok(await world.client.get(path, params={"as_agent": "true"}))
    assert "takes SQL" in as_person["how_to_query"]
    assert "takes SQL" not in as_agent["how_to_query"]
    assert as_agent["source"]["query_language"] == "definition"
    assert as_agent["catalog"]["example_queries"] == []


async def test_a_new_source_takes_definitions_not_sql(world: World, club: dict[str, Any]) -> None:
    ws = club["ws"]
    async with agent(world, club) as session:
        described = ok(await session.get(f"/api/v1/workspaces/{ws}/sources/demo-club/describe"))
        assert described["source"]["agent_sql"] is False
        assert described["source"]["query_language"] == "definition"
        catalog = described["catalog"]
        assert catalog["example_queries"] == [] and catalog["example_definitions"]
        columns = {
            (d["name"], c["name"]): c["roles"] for d in catalog["datasets"] for c in d["columns"]
        }
        assert columns[("marketing_contacts", "email")]["filter"] == "is_null only"
        assert columns[("marketing_contacts", "fan_id")] == {
            "filter": False,
            "group_by": False,
            "measures": [],
        }
        assert columns[("marketing_contacts", "tier")]["group_by"] is True
        assert columns[("marketing_contacts", "internal_score")]["measures"] == []
        assert columns[("fan_orders", "amount")]["measures"] == ["sum", "avg"]

        body = err(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": "SELECT email FROM marketing_contacts",
                },
            ),
            403,
            "agent_sql_disabled",
        )
        assert "definition" in body["details"]["hint"]
        err(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": "SELECT email FROM marketing_contacts",
                    "definition": {"where": ACTIVE_NL_BE},
                },
            ),
            422,
            "validation_failed",
        )


async def test_questions_return_protected_totals(
    world: World, club: dict[str, Any], databases: dict[str, str]
) -> None:
    ws = club["ws"]
    async with agent(world, club) as session:
        question = {
            "source_id": "demo-club",
            "purpose": "analysis",
            "measures": ["people", "fan_orders:count", "fan_orders.amount:sum"],
            "by": ["tier"],
        }
        answer = ok(await session.post(f"/api/v1/workspaces/{ws}/questions", json=question), 201)
        assert answer["columns"] == ["tier", "people", "fan_orders_count", "fan_orders_amount_sum"]
        assert [cell["tier"] for cell in answer["cells"]] == ["bronze", "gold", "silver"]
        assert answer["description"].startswith("People, number of fan_orders and sum of")
        exact = {
            row[0]: row[1:]
            for row in truth(
                databases,
                # People without orders count too: the orders only feed measures.
                "SELECT m.tier, count(DISTINCT m.email), count(o.fan_id), sum(o.amount), "
                "max(per.total) FROM padhoc.marketing_contacts m "
                "LEFT JOIN padhoc.fan_orders o ON o.fan_id = m.fan_id "
                "LEFT JOIN (SELECT fan_id, sum(amount) AS total FROM padhoc.fan_orders "
                "GROUP BY fan_id) per ON per.fan_id = m.fan_id GROUP BY m.tier",
            )
        }
        for cell in answer["cells"]:
            people, orders, amount, largest = exact[cell["tier"]]
            assert abs(cell["people"] - people) <= COUNT_SPREAD
            assert abs(cell["fan_orders_amount_sum"] - float(amount)) <= float(largest) + 0.01
            assert abs(cell["fan_orders_count"] - orders) <= 3  # one person has at most 3 orders

        again = ok(await session.post(f"/api/v1/workspaces/{ws}/questions", json=question), 201)
        assert again["cells"] == answer["cells"], "the same people always get the same noise"
        assert again["number"] == answer["number"] + 1

        by_tier = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={**question, "measures": ["people"]},
            ),
            201,
        )
        gold = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={
                    "source_id": "demo-club",
                    "purpose": "analysis",
                    "measures": ["people"],
                    "where": [{"any": [{"field": "tier", "in": ["gold"]}]}],
                },
            ),
            201,
        )
        gold_cell = next(c for c in by_tier["cells"] if c["tier"] == "gold")
        assert gold["cells"] == [{"people": gold_cell["people"]}], "phrasing changes nothing"

        small = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={
                    "source_id": "demo-club",
                    "purpose": "analysis",
                    "measures": ["people"],
                    "by": ["tier"],
                    # 12 bronze, 6 silver and 3 gold fans in the demo data: gold is below k.
                    "where": [{"field": "internal_score", "between": [50, 50.1]}],
                },
            ),
            201,
        )
        assert "withheld_cells" not in small, "how many groups are small is not published"
        assert small["withheld"] == f"groups with fewer than {K} people are not shown"
        # Gold is below k and never shown; bronze is well above it. Silver, one above k, shows
        # when its noise keeps it at k or more: the threshold moves with the noise.
        tiers = [cell["tier"] for cell in small["cells"]]
        assert tiers in (["bronze", "silver"], ["bronze"])
        assert all(cell["people"] >= K for cell in small["cells"])

        rejected = err(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={
                    "source_id": "demo-club",
                    "purpose": "analysis",
                    "measures": ["people", "internal_score:avg"],
                    "where": [{"field": "email", "eq": "fan7@example.org"}],
                },
            ),
            422,
            "query_rejected",
        )
        codes = {p["code"] for p in rejected["details"]["problems"]}
        assert codes == {"sensitive_filter", "not_a_measure"}

        fetched = ok(await session.get(f"/api/v1/workspaces/{ws}/questions/{answer['number']}"))
        assert fetched["cells"] == answer["cells"] and fetched["id"] == answer["id"]


async def test_a_structured_list_seals_with_a_holdout(
    world: World, club: dict[str, Any], databases: dict[str, str]
) -> None:
    ws = club["ws"]
    definition = {
        "where": ACTIVE_NL_BE,
        "columns": ["first_name", "tier", {"name": "spent", "sum": "fan_orders.amount"}],
    }
    async with agent(world, club) as session:
        preview = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": definition},
            )
        )
        assert preview["query"]["definition"]["where"] == ACTIVE_NL_BE
        assert "country is NL or BE" in preview["query"]["description"]
        assert preview["report"]["perturbed"] is True
        (exact,) = truth(
            databases,
            "SELECT count(*) FROM padhoc.marketing_contacts WHERE country IN ('NL', 'BE') "
            "AND last_event_at >= now() - interval '365 days'",
        )[0]
        assert abs(preview["estimated_rows"] - exact) <= COUNT_SPREAD

        async def seal(body: dict[str, Any]) -> dict[str, Any]:
            created = ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/snapshots",
                    json={"source_id": "demo-club", "purpose": "marketing", "definition": body},
                ),
                202,
            )
            return await _wait_sealed(session, world, ws, created["id"])

        full = await seal(definition)
        held = await seal({**definition, "holdout": 0.1})
        assert full["columns"] == ["email", "first_name", "tier", "spent"]
        assert full["description"] and "10% held out" in held["description"]
        assert held["definition"]["holdout_seed"] == "padhoc"
        assert 0.86 < held["rows"]["count"] / full["rows"]["count"] < 0.94

        saved = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/lists",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "name": "Active NL and BE",
                    "definition": {**definition, "holdout": 0.1},
                },
            )
        )
        assert saved["definition"]["holdout"] == 0.1
        for _ in range(2):
            refreshed = ok(
                await session.post(f"/api/v1/workspaces/{ws}/lists/{saved['id']}/refresh"), 202
            )
            sealed = await _wait_sealed(session, world, ws, refreshed["id"])
        diff = sealed["report"]["diff"]
        # Nobody in or out reads like fewer than k: withheld, never an exact zero.
        assert diff["added"] is None and diff["removed"] is None, "the same people stay held out"


async def test_a_delivery_cites_its_questions(world: World, club: dict[str, Any]) -> None:
    ws = club["ws"]
    async with agent(world, club) as session:
        question = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "measures": ["people"],
                    "by": ["country"],
                    "where": [{"segment": "active_fan"}],
                },
            ),
            201,
        )
        created = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "definition": {"where": ACTIVE_NL_BE, "columns": ["tier"]},
                },
            ),
            202,
        )
        snapshot = await _wait_sealed(session, world, ws, created["id"])
        err(
            await session.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": snapshot["id"],
                    "destination": "pull",
                    "list_name": "NL and BE",
                    "questions": ["9999"],
                },
            ),
            404,
            "unknown_question",
        )
        delivery = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": snapshot["id"],
                    "destination": "pull",
                    "list_name": "NL and BE",
                    "rationale": "NL and BE hold most active fans; start there.",
                    "questions": [str(question["number"])],
                },
            ),
            202,
        )
        assert delivery["rationale"].startswith("NL and BE") and delivery["questions"] == [
            question["id"]
        ]
    pending = ok(await world.client.get(f"/api/v1/workspaces/{ws}/approvals"))["items"]
    detail = next(a for a in pending if a["delivery"]["id"] == delivery["id"])
    assert detail["delivery"]["rationale"] == "NL and BE hold most active fans; start there."
    assert detail["questions"][0]["cells"] == question["cells"]
    assert detail["snapshot"]["description"].startswith("marketing_contacts where in segment")


async def test_agents_propose_segments_and_admins_publish_them(
    world: World, club: dict[str, Any]
) -> None:
    ws = club["ws"]
    spent_on = (
        "(SELECT coalesce(sum(o.amount), 0) FROM fan_orders o "
        "WHERE o.fan_id = marketing_contacts.fan_id AND o.category = '{}')"
    )
    condition = f"{spent_on.format('merchandise')} > {spent_on.format('ticket')}"
    regulars = {"where": [{"segment": "merch_over_tickets"}], "columns": ["tier"]}
    async with agent(world, club) as session:
        err(
            await session.post(
                f"/api/v1/workspaces/{ws}/segments/proposals",
                json={
                    "source_id": "demo-club",
                    "slug": "sleepy",
                    "name": "Sleepy",
                    "definition": "pg_sleep(10) IS NOT NULL",
                    "datasets": ["marketing_contacts"],
                },
            ),
            422,
            "validation_failed",
        )
        proposal = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/segments/proposals",
                json={
                    "source_id": "demo-club",
                    "slug": "merch_over_tickets",
                    "name": "Merchandise over tickets",
                    "definition": condition,
                    "datasets": ["marketing_contacts"],
                    "note": "Spends more on merchandise than on tickets; a definition cannot "
                    "compare two totals.",
                },
            ),
            201,
        )
        assert proposal["status"] == "proposed"
        before = err(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": regulars},
            ),
            422,
            "query_rejected",
        )
        assert before["details"]["problems"][0]["code"] == "unknown_segment"
        err(
            await session.post(
                f"/api/v1/workspaces/{ws}/segments/proposals/{proposal['id']}/accept", json={}
            ),
            403,
            "forbidden",
        )

    accepted = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/segments/proposals/{proposal['id']}/accept", json={}
        )
    )
    assert accepted["status"] == "accepted" and accepted["catalog_version_id"]
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/catalogs/{accepted['catalog_version_id']}/publish", json={}
        )
    )
    async with agent(world, club) as session:
        preview = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": regulars},
            )
        )
        assert preview["estimated_rows"] and preview["query"]["segments"] == ["merch_over_tickets"]


async def test_analyze_over_mcp(world: World, club: dict[str, Any]) -> None:
    headers = {
        "Authorization": f"Bearer {club['agent']}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    call = await world.client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "analyze",
                "arguments": {
                    "source": "demo-club",
                    "purpose": "analysis",
                    "measures": ["people", "events_attended:avg"],
                    "by": ["events_attended"],
                    "where": [{"not": {"field": "tier", "eq": "bronze"}}],
                },
            },
        },
    )
    result = call.json()["result"]
    assert result.get("isError") is not True, result
    answer = result["structuredContent"]
    buckets = {c["events_attended"] for c in answer["cells"]}
    assert "1 to under 5" in buckets
    assert buckets <= {"under 1", "1 to under 5", "5 to under 10", "10 to under 25", "25 and over"}
    assert all(
        c["events_attended_avg"] is None or c["events_attended_avg"] >= 0 for c in answer["cells"]
    )
    assert "@" not in str(answer), "no addresses in an answer"


async def test_root_measures_count_each_person_once(
    world: World, club: dict[str, Any], databases: dict[str, str]
) -> None:
    """Every fan has two or three orders; their own events_attended must not be summed once
    per order."""
    ws = club["ws"]
    async with agent(world, club) as session:
        answer = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={
                    "source_id": "demo-club",
                    "purpose": "analysis",
                    "measures": ["people", "events_attended:sum", "fan_orders:count"],
                    "by": ["tier"],
                },
            ),
            201,
        )
    exact = {
        row[0]: row[1:]
        for row in truth(
            databases,
            "SELECT tier, count(*), sum(events_attended), max(events_attended) "
            "FROM padhoc.marketing_contacts GROUP BY tier",
        )
    }
    for cell in answer["cells"]:
        people, total, largest = exact[cell["tier"]]
        assert abs(cell["people"] - people) <= COUNT_SPREAD
        assert abs(cell["events_attended_sum"] - float(total)) <= float(largest) + 0.01


async def test_nobody_looks_like_a_few_people(world: World, club: dict[str, Any]) -> None:
    """Three gold fans score between 50 and 50.1; nobody scores above 1000. An agent cannot
    tell the two apart, in a question or in a preview."""
    ws = club["ws"]
    few = [{"field": "tier", "eq": "gold"}, {"field": "internal_score", "between": [50, 50.1]}]
    nobody = [{"field": "tier", "eq": "gold"}, {"field": "internal_score", "gt": 1000}]
    async with agent(world, club) as session:
        answers = [
            ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/questions",
                    json={
                        "source_id": "demo-club",
                        "purpose": "analysis",
                        "measures": ["people"],
                        "where": where,
                    },
                ),
                201,
            )
            for where in (few, nobody)
        ]
        previews = [
            ok(
                await session.post(
                    f"/api/v1/workspaces/{ws}/preview",
                    json={
                        "source_id": "demo-club",
                        "purpose": "analysis",
                        "definition": {"where": where, "columns": ["tier"]},
                    },
                )
            )
            for where in (few, nobody)
        ]
    published = ("cells", "withheld", "withheld_values", "warnings", "truncated")
    few_answer, nobody_answer = ({k: a[k] for k in published} for a in answers)
    assert few_answer == nobody_answer
    assert answers[0]["cells"] == [] and answers[0]["warnings"]
    for preview in previews:
        assert preview["estimated_rows"] is None and preview["estimated_rows_fewer_than"] == K
    assert previews[0]["report"]["rows"] == previews[1]["report"]["rows"]
    assert previews[0]["report"]["warnings"] == previews[1]["report"]["warnings"]


# Every fan, a third of them without an e-mail address: what the key of a source does not reach.
ALL_FANS_VIEW = """
CREATE OR REPLACE VIEW padhoc.all_fans AS
SELECT f.fan_id, CASE WHEN f.fan_id % 3 = 0 THEN NULL ELSE f.email END AS email, f.country, f.tier
FROM demo.fans f
"""
ALL_FANS = {
    "name": "all_fans",
    "description": "Every fan, with or without an e-mail address.",
    "grain": "one row per fan",
    "purposes": ["analysis", "marketing"],
    "columns": [
        {"name": "fan_id", "type": "integer", "nullable": False},
        {"name": "email", "type": "text", "pii": True},
        {"name": "country", "type": "text", "allowed_values": ["NL", "BE", "DE", "GB", "ES"]},
        {"name": "tier", "type": "text", "allowed_values": ["bronze", "silver", "gold"]},
    ],
}


def catalog_with_all_fans(person_column: str | None) -> str:
    catalog = yaml.safe_load(CATALOG_YAML)
    extra = {"person_column": person_column} if person_column else {}
    catalog["datasets"].append({**ALL_FANS, **extra})
    return yaml.safe_dump(catalog, sort_keys=False)


async def test_questions_count_people_without_a_key(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any], databases: dict[str, str]
) -> None:
    """Counted by the key, fans without an address are in no number, and the answer says so.
    Once the catalog names the column every fan has, a question counts them all, and the list
    from the same conditions still holds only the people it can reach (ADR 0015)."""
    with psycopg.connect(databases["demo"], autocommit=True) as connection:
        connection.execute(ALL_FANS_VIEW)
    created = await demo_workspace(
        world,
        demo_connection,
        "Keyless club",
        agent_sql=False,
        catalog=catalog_with_all_fans(None),
        purposes=["marketing", "analysis"],
    )
    ws = created["ws"]
    exact = {
        tier: (everyone, reachable)
        for tier, everyone, reachable in truth(
            databases, "SELECT tier, count(*), count(email) FROM padhoc.all_fans GROUP BY tier"
        )
    }
    assert exact["bronze"][0] - exact["bronze"][1] > 1000, "the view holds fans without a key"
    per_tier = {
        "source_id": "demo-club",
        "purpose": "analysis",
        "dataset": "all_fans",
        "measures": ["people"],
        "by": ["tier"],
    }
    questions = f"/api/v1/workspaces/{ws}/questions"
    async with world.agent(created["agent"]) as session:
        by_key = ok(await session.post(questions, json=per_tier), 201)
        assert by_key["counted_by"] == "all_fans.email"
        assert any("without one" in warning for warning in by_key["warnings"])
        assert {cell["tier"] for cell in by_key["cells"]} == set(exact)
        for cell in by_key["cells"]:
            assert abs(cell["people"] - exact[cell["tier"]][1]) <= COUNT_SPREAD

        draft = ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/templates/{created['template']['id']}/catalogs",
                json={"yaml": catalog_with_all_fans("fan_id")},
            )
        )
        ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}
            )
        )

        by_person = ok(await session.post(questions, json=per_tier), 201)
        assert by_person["counted_by"] == "all_fans.fan_id" and by_person["warnings"] == []
        for cell in by_person["cells"]:
            assert abs(cell["people"] - exact[cell["tier"]][0]) <= COUNT_SPREAD

        described = ok(await session.get(f"/api/v1/workspaces/{ws}/sources/demo-club/describe"))
        counted = {d["name"]: d["counts_people_by"] for d in described["catalog"]["datasets"]}
        assert counted == {"marketing_contacts": "fan_id", "fan_orders": None, "all_fans": "fan_id"}

        # The list: only fans with a key, and the same number for them as a question gives, so
        # asking both ways tells nothing more about them.
        bronze = [{"field": "tier", "eq": "bronze"}]
        preview = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "definition": {"dataset": "all_fans", "where": bronze, "columns": ["tier"]},
                },
            )
        )
        reachable = ok(
            await session.post(
                questions,
                json={
                    **per_tier,
                    "by": [],
                    "where": [*bronze, {"field": "email", "is_null": False}],
                },
            ),
            201,
        )
        # The same list written as SQL, once an admin lets the source take it.
        ok(
            await world.client.patch(
                f"/api/v1/workspaces/{ws}/sources/demo-club", json={"agent_sql": True}
            )
        )
        written = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "query": "SELECT email, tier FROM all_fans WHERE tier = 'bronze'",
                },
            )
        )
    assert abs(preview["estimated_rows"] - exact["bronze"][1]) <= COUNT_SPREAD
    assert preview["estimated_rows"] == reachable["cells"][0]["people"]
    assert written["estimated_rows"] == preview["estimated_rows"]
    for report in (preview["report"], written["report"]):
        assert "null" not in report["rows"]["invalid_reasons"], "nobody without a key is in it"
    assert "@" not in str(by_person), "no addresses in an answer"


# Order lines as a shop has them: one row per line, and the e-mail address is missing on two
# lines in five (NULL) or empty on one in five.
ORDER_LINES_VIEW = """
CREATE OR REPLACE VIEW padhoc.order_lines AS
SELECT o.order_id AS line_id,
       CASE o.order_id % 5 WHEN 0 THEN NULL WHEN 1 THEN NULL WHEN 2 THEN '' ELSE f.email END AS email,
       o.amount, CASE o.category WHEN 'food' THEN 'food' ELSE 'other' END AS kind
FROM demo.orders o JOIN demo.fans f ON f.fan_id = o.fan_id
"""
ORDER_LINES = {
    "name": "order_lines",
    "description": "Every order line, with the buyer's e-mail address when it is known.",
    "grain": "one row per order line",
    "purposes": ["analysis", "marketing"],
    "columns": [
        {"name": "line_id", "type": "integer", "nullable": False},
        {"name": "email", "type": "text", "pii": True},
        {"name": "amount", "type": "number"},
        {"name": "kind", "type": "text", "allowed_values": ["food", "other"]},
    ],
}
# Per kind: lines, revenue and the largest line; then the same for lines with an address,
# where one buyer's lines add up, and the number of buyers.
ORDER_LINES_TRUTH = """
WITH named AS (
    SELECT kind, email, count(*) AS lines, sum(amount) AS amount
    FROM padhoc.order_lines WHERE email <> '' GROUP BY kind, email
), buyers AS (
    SELECT kind, count(*) AS buyers, sum(lines) AS lines, sum(amount) AS amount,
           max(lines) AS most_lines, max(amount) AS largest
    FROM named GROUP BY kind
)
SELECT o.kind, count(*), sum(o.amount), max(o.amount),
       b.buyers, b.lines, b.amount, b.most_lines, b.largest
FROM padhoc.order_lines o JOIN buyers b USING (kind)
GROUP BY o.kind, b.buyers, b.lines, b.amount, b.most_lines, b.largest
"""


def catalog_with_order_lines(row_column: str | None) -> str:
    catalog = yaml.safe_load(CATALOG_YAML)
    extra = {"row_column": row_column} if row_column else {}
    catalog["datasets"].append({**ORDER_LINES, **extra})
    return yaml.safe_dump(catalog, sort_keys=False)


async def test_questions_about_order_lines_are_complete(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any], databases: dict[str, str]
) -> None:
    """A dataset with many rows per person answers with whole totals: a buyer's lines add up.
    Lines without an address are in no number until the catalog names the row column; then
    each counts on its own and revenue is complete (ADR 0015)."""
    with psycopg.connect(databases["demo"], autocommit=True) as connection:
        connection.execute(ORDER_LINES_VIEW)
    created = await demo_workspace(
        world,
        demo_connection,
        "Line shop",
        agent_sql=False,
        catalog=catalog_with_order_lines(None),
        purposes=["marketing", "analysis"],
    )
    ws = created["ws"]
    exact = {
        row[0]: [float(value) for value in row[1:]] for row in truth(databases, ORDER_LINES_TRUTH)
    }
    assert set(exact) == {"food", "other"}
    assert exact["other"][6] == 2, "some buyers have two lines of one kind"
    question = {
        "source_id": "demo-club",
        "purpose": "analysis",
        "dataset": "order_lines",
        "measures": ["people", "amount:sum"],
        "by": ["kind"],
    }
    questions = f"/api/v1/workspaces/{ws}/questions"
    async with world.agent(created["agent"]) as session:
        named = ok(await session.post(questions, json=question), 201)
        assert named["counted_by"] == "order_lines.email"
        assert any("without one" in warning for warning in named["warnings"])
        assert {cell["kind"] for cell in named["cells"]} == set(exact)
        for cell in named["cells"]:
            lines, revenue, _, buyers, _, with_address, _, largest = exact[cell["kind"]]
            assert abs(cell["people"] - buyers) <= COUNT_SPREAD, "an empty address is nobody"
            assert abs(cell["amount_sum"] - with_address) <= largest, "a buyer's lines add up"
            assert with_address < 0.5 * revenue, "and most revenue is still missing"
        rejected = err(
            await session.post(questions, json={**question, "measures": ["order_lines:count"]}),
            422,
            "query_rejected",
        )
        assert rejected["details"]["problems"][0]["code"] == "bad_measure"

        draft = ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/templates/{created['template']['id']}/catalogs",
                json={"yaml": catalog_with_order_lines("line_id")},
            )
        )
        ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}
            )
        )

        whole = ok(
            await session.post(
                questions,
                json={**question, "measures": ["people", "order_lines:count", "amount:sum"]},
            ),
            201,
        )
        assert whole["counted_by"] == "order_lines.email, else order_lines.line_id"
        assert whole["warnings"] == []
        for cell in whole["cells"]:
            lines, revenue, largest_line, buyers, named_lines, _, most_lines, largest = exact[
                cell["kind"]
            ]
            assert abs(cell["order_lines_count"] - lines) <= most_lines
            assert abs(cell["amount_sum"] - revenue) <= max(largest, largest_line)
            unnamed = lines - named_lines
            assert abs(cell["people"] - (buyers + unnamed)) <= COUNT_SPREAD, (
                "a line without an address is one person of its own"
            )

        rejected = err(
            await session.post(
                questions, json={**question, "measures": ["people", "fan_orders:count"]}
            ),
            422,
            "query_rejected",
        )
        assert rejected["details"]["problems"][0]["code"] == "many_rows_per_person"
        described = ok(await session.get(f"/api/v1/workspaces/{ws}/sources/demo-club/describe"))
        lines_dataset = described["catalog"]["datasets"][-1]
        assert lines_dataset["counts_people_by"] == "email"
        assert lines_dataset["counts_rows_by"] == "line_id"
    assert "@" not in str(whole), "no addresses in an answer"


async def test_tokens_read_only_their_purposes_and_perturbed_snapshots(
    world: World, club: dict[str, Any]
) -> None:
    ws = club["ws"]
    async with agent(world, club) as session:
        analysis = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/questions",
                json={"source_id": "demo-club", "purpose": "analysis", "measures": ["people"]},
            ),
            201,
        )
    marketing_only = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "marketing only", "purposes": ["marketing"]},
        )
    )
    async with world.agent(marketing_only["token"]) as session:
        err(
            await session.get(f"/api/v1/workspaces/{ws}/questions/{analysis['number']}"),
            404,
            "unknown_question",
        )
        listed = ok(await session.get(f"/api/v1/workspaces/{ws}/questions"))["items"]
        assert analysis["id"] not in {item["id"] for item in listed}

        definition = {"where": ACTIVE_NL_BE, "columns": ["tier"]}
        preview = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": definition},
            )
        )
        assert preview["report"]["rows"]["count"] == preview["estimated_rows"], "one count"
        created = ok(
            await session.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "definition": {"where": ACTIVE_NL_BE, "columns": ["tier"]},
                },
            ),
            202,
        )
        assert created["rows"] == {
            "count": None,
            "source_rows": None,
            "invalid": None,
            "duplicates": None,
        }, "the count taken at creation is exact, so a token does not see it"
        seen = await _wait_sealed(session, world, ws, created["id"])
        err(
            await session.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": seen["id"],
                    "destination": "pull",
                    "list_name": "Cites another purpose",
                    "questions": [str(analysis["number"])],
                },
            ),
            404,
            "unknown_question",
        )
        listed_snapshots = ok(await session.get(f"/api/v1/workspaces/{ws}/snapshots"))["items"]
    exact = ok(await world.client.get(f"/api/v1/workspaces/{ws}/snapshots/{created['id']}"))
    assert exact["report"]["rows"]["count"] == exact["rows"]["count"]
    assert "perturbed" not in exact["report"] and "agent_view" not in exact["report"]
    assert seen["report"]["perturbed"] is True
    assert abs(seen["rows"]["count"] - exact["rows"]["count"]) <= COUNT_SPREAD
    assert seen["rows"]["source_rows"] == preview["estimated_rows"], (
        "the rows the source returned are the people the preview counted in SQL: same noise"
    )
    assert seen["report"]["rows"]["count"] == seen["rows"]["count"]
    assert seen["report"]["distributions"]["tier"]["distinct"] is None
    assert "_cell_key" not in str(seen) and "_cell_key" not in str(exact)
    row = next(s for s in listed_snapshots if s["id"] == created["id"])
    assert row["row_count"] == seen["rows"]["count"]
