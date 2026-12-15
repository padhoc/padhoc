"""Files of rows (ADR 0016), end to end: an agent asks for every order line of one month to
prepare a dataset for a partner. Padhoc writes the SQL, seals a file whose rows are order lines
with the buyers in its index, and only the listed columns leave."""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
import psycopg
import pytest
import yaml

from padhoc_core.disclosure import COUNT_SPREAD

from .conftest import World
from .flows import CATALOG_YAML, _wait_sealed, demo_workspace, err, ok

pytestmark = pytest.mark.db

MONTH = [
    {"field": "ordered_at", "gte": "2025-03-01"},
    {"field": "ordered_at", "lt": "2025-04-01"},
]
COLUMNS = ["order_id", "amount", "category", "ordered_at"]
DEFINITION = {"per": "row", "dataset": "fan_orders", "where": MONTH, "columns": COLUMNS}
# The lines of March 2025 whose buyer has an address in marketing_contacts, the buyers, and the
# most lines one buyer has.
TRUTH = """
SELECT count(*), count(DISTINCT fan_id), max(lines)
FROM (
    SELECT o.fan_id, count(*) OVER (PARTITION BY o.fan_id) AS lines
    FROM padhoc.fan_orders o JOIN padhoc.marketing_contacts m USING (fan_id)
    WHERE o.ordered_at >= '2025-03-01' AND o.ordered_at < '2025-04-01'
) AS lines
"""


def catalog_with_order_lines() -> str:
    catalog = yaml.safe_load(CATALOG_YAML)
    for dataset in catalog["datasets"]:
        if dataset["name"] == "fan_orders":
            dataset["row_column"] = "order_id"
    return yaml.safe_dump(catalog, sort_keys=False)


@pytest.fixture(scope="module")
async def shop(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    created = await demo_workspace(
        world,
        demo_connection,
        "Partner shop",
        agent_sql=False,
        catalog=catalog_with_order_lines(),
        purposes=["marketing", "analysis"],
    )
    ws = created["ws"]
    for body in (
        {"name": "Partner feed", "slug": "partner-feed", "type": "feed", "config": {}},
        {"name": "Pull", "slug": "pull", "type": "pull", "config": {}},
    ):
        created[body["slug"]] = ok(
            await world.client.post(f"/api/v1/workspaces/{ws}/destinations", json=body)
        )
    return created


async def test_an_agent_makes_a_file_of_one_months_order_lines(
    world: World, shop: dict[str, Any], databases: dict[str, str]
) -> None:
    ws = shop["ws"]
    with psycopg.connect(databases["demo"]) as connection:
        row = connection.execute(TRUTH).fetchone()
    assert row is not None
    lines, buyers, most = (int(value) for value in row)
    assert lines > 50 and buyers >= 5 and most >= 1

    async with world.agent(shop["agent"]) as agent:
        preview = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": DEFINITION},
            )
        )
        assert preview["query"]["per"] == "row" and preview["query"]["kept_inside"] == ["email"]
        assert preview["query"]["description"].startswith("Every row of fan_orders where")
        assert abs(preview["estimated_people"] - buyers) <= COUNT_SPREAD
        # Perturbed per buyer, and never below the number of buyers shown.
        assert abs(preview["estimated_rows"] - lines) <= max(most, COUNT_SPREAD)
        report = preview["report"]
        assert report["distributions"] == {} and report["examples"]
        assert all(set(example) == set(COLUMNS) for example in report["examples"])
        assert "@" not in str(preview), "no address reaches the agent"

        created = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "purpose": "marketing", "definition": DEFINITION},
            ),
            202,
        )
        sealed = await _wait_sealed(agent, world, ws, created["id"])
        assert sealed["per"] == "row" and sealed["columns"] == COLUMNS
        assert sealed["kept_inside"] == ["email"]
        view = sealed["report"]
        assert "@" not in str(sealed)

        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={"snapshot_id": sealed["id"], "destination": "pull", "list_name": "March"},
            ),
            422,
            "rows_not_accepted",
        )
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": sealed["id"],
                    "destination": "partner-feed",
                    "list_name": "Orders March",
                    "rationale": "The merchandise partner settles March on these lines.",
                },
            ),
            202,
        )
        await world.drain()
        delivery = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
        assert delivery["status"] == "pending_approval", delivery

    exact = ok(
        await world.client.get(
            f"/api/v1/workspaces/{ws}/snapshots/{sealed['id']}",
            params={"include_manifest": "true"},
        )
    )
    # The demo holds malformed addresses; their lines are dropped, as from a list.
    invalid = int(exact["rows"]["invalid"])
    assert 0 < invalid < 0.05 * lines
    kept = lines - invalid
    assert exact["rows"]["count"] == kept
    assert exact["report"]["people"] == {"count": buyers - invalid, "unnamed_rows": 0}
    assert exact["manifest"]["grain"]["columns"] == COLUMNS
    assert exact["manifest"]["membership_index"]["entries"] == buyers - invalid
    assert abs(view["people"]["count"] - (buyers - invalid)) <= COUNT_SPREAD
    assert abs(view["rows"]["count"] - kept) <= max(most, COUNT_SPREAD)
    ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/approvals/{delivery['approval']['id']}/approve", json={}
        )
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as partner:
        address = str(shop["partner-feed"]["feed_address"]).removeprefix("http://test")
        fetched = await partner.get(address + "/orders-march.csv")
    assert fetched.status_code == 200, fetched.text
    rows = list(csv.reader(io.StringIO(fetched.text)))
    assert rows[0] == COLUMNS and len(rows) - 1 == kept, "every line, only these columns"
    assert "@" not in fetched.text


async def test_a_dataset_without_a_row_column_says_how_to_open_it(
    world: World, shop: dict[str, Any]
) -> None:
    async with world.agent(shop["agent"]) as agent:
        rejected = err(
            await agent.post(
                f"/api/v1/workspaces/{shop['ws']}/preview",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "definition": {
                        "per": "row",
                        "dataset": "marketing_contacts",
                        "columns": ["tier"],
                    },
                },
            ),
            422,
            "query_rejected",
        )
    (problem,) = rejected["details"]["problems"]
    assert problem["code"] == "no_row_column" and "row_column" in problem["hint"]


async def test_a_file_of_rows_can_be_a_living_list(world: World, shop: dict[str, Any]) -> None:
    """A partner gets the file every month: each refresh is a new sealed file and approval."""
    ws = shop["ws"]
    async with world.agent(shop["agent"]) as agent:
        saved = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/lists",
                json={
                    "source_id": "demo-club",
                    "purpose": "marketing",
                    "name": "Partner lines",
                    "destination": "partner-feed",
                    "definition": {
                        **DEFINITION,
                        "where": [{"field": "ordered_at", "within": "1y"}],
                    },
                },
            )
        )
        assert saved["definition"]["per"] == "row"
        refreshed = ok(
            await agent.post(f"/api/v1/workspaces/{ws}/lists/{saved['id']}/refresh"), 202
        )
        await world.drain()
        await world.drain()
        snapshot = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{refreshed['id']}"))
        assert snapshot["status"] == "sealed" and snapshot["per"] == "row"
        items = ok(
            await agent.get(f"/api/v1/workspaces/{ws}/deliveries?snapshot_id={snapshot['id']}")
        )["items"]
        assert len(items) == 1 and items[0]["status"] == "pending_approval", items
