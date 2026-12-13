"""A source's error text quotes the value that failed. Through a cast in ORDER BY, an agent
could read any cell of a chosen row that way, one per preview: the tool result names the error
instead."""

from __future__ import annotations

from typing import Any

import psycopg
import pytest

from .conftest import World
from .flows import demo_workspace, err

pytestmark = pytest.mark.db


async def test_a_failed_cast_does_not_quote_the_value(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    with psycopg.connect(**demo_connection) as conn:
        row = conn.execute("SELECT first_name FROM padhoc.marketing_contacts WHERE fan_id = 1")
        first_name = str(row.fetchone()[0])  # type: ignore[index]
    demo = await demo_workspace(world, demo_connection, "source errors")
    preview = f"/api/v1/workspaces/{demo['ws']}/preview"
    body = {"source_id": "demo-club", "purpose": "marketing"}
    async with world.agent(demo["agent"]) as agent:
        failed = err(
            await agent.post(
                preview,
                json={
                    **body,
                    "query": "SELECT email FROM marketing_contacts WHERE fan_id = 1 "
                    "ORDER BY CAST(first_name AS INTEGER)",
                },
            ),
            422,
            "query_failed",
        )
        assert first_name not in failed["message"]
        assert "invalid_text_representation" in failed["message"]
        # An error about the query itself still says what is wrong.
        unknown = err(
            await agent.post(
                preview,
                json={**body, "query": "SELECT email FROM marketing_contacts ORDER BY nope"},
            ),
            422,
            "query_failed",
        )
        assert 'column "nope" does not exist' in unknown["message"]
