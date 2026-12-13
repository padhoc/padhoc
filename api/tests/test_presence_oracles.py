"""Ways a token could learn whether one known person is in the source. Each test builds the
oracle the way an agent would and checks it answers nothing."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest

from .conftest import World
from .flows import demo_workspace, mcp_call

pytestmark = pytest.mark.db


def _people(demo_connection: dict[str, Any]) -> tuple[str, list[int]]:
    """One person's address, and four other people's ids (k is 5 in the tests)."""
    with psycopg.connect(**demo_connection) as conn:
        rows = conn.execute(
            "SELECT fan_id, email FROM padhoc.marketing_contacts ORDER BY fan_id LIMIT 5"
        )
        found = rows.fetchall()
    return str(found[-1][1]), [int(r[0]) for r in found[:4]]


async def test_nullif_does_not_compare_an_address(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    """``NULLIF(email, '…') IS NULL`` is ``email = '…'``: four other people plus the target
    would cross k exactly when the target is in the source."""
    address, others = _people(demo_connection)
    demo = await demo_workspace(world, demo_connection, "nullif presence")
    ids = ", ".join(str(i) for i in others)
    for target in (address, "nobody@example.invalid"):
        query = (
            "SELECT email FROM marketing_contacts "
            f"WHERE NULLIF(email, '{target}') IS NULL OR fan_id IN ({ids})"
        )
        result = await mcp_call(
            world,
            demo["agent"],
            "preview_query",
            {"source": "demo-club", "purpose": "marketing", "query": query},
        )
        assert "cannot be compared with a value" in result.get("error", ""), result


async def test_a_list_below_k_says_nothing_of_its_size(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    """The preview withheld its count below k but published how many rows it sampled, which
    for a small list is all of them: one to four people read as 1 to 4."""
    _address, others = _people(demo_connection)
    demo = await demo_workspace(world, demo_connection, "small lists")
    for size in (1, 4):
        ids = ", ".join(str(i) for i in others[:size])
        query = f"SELECT email FROM marketing_contacts WHERE fan_id IN ({ids})"
        result = await mcp_call(
            world,
            demo["agent"],
            "preview_query",
            {"source": "demo-club", "purpose": "marketing", "query": query},
        )
        assert result["estimated_rows"] is None and result["estimated_rows_fewer_than"] == 5
        report = result["report"]
        assert "sample_rows" not in report and report["based_on_sample"] is False
        assert report["rows"]["count"] is None


async def test_the_key_cannot_be_reworded_for_new_noise(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    """The noise is keyed on the key's text: with upper(email), email || 'x' and so on, one set
    of people got a new count per wording, and the extremes of thirty previews gave the exact
    count. Only the key itself is accepted."""
    demo = await demo_workspace(world, demo_connection, "key wordings")
    population = "FROM marketing_contacts WHERE fan_id BETWEEN 1 AND 40"
    plain = await mcp_call(
        world,
        demo["agent"],
        "preview_query",
        {"source": "demo-club", "purpose": "marketing", "query": f"SELECT email {population}"},
    )
    assert plain["estimated_rows"]
    for key in ("upper(email)", "lower(email)", "CAST(email AS TEXT)", "(email || 'k7')"):
        reworded = await mcp_call(
            world,
            demo["agent"],
            "preview_query",
            {
                "source": "demo-club",
                "purpose": "marketing",
                "query": f"SELECT {key} AS email {population}",
            },
        )
        assert "must be selected as it is" in reworded.get("error", ""), (key, reworded)
