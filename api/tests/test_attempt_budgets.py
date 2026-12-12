"""A token's hourly budget counts every attempt that reached the source, also one that failed
afterwards: the attempt is recorded on its own before the source is asked, so a rollback of the
request no longer undoes it. Mistakes Padhoc can see without the source (a bad ttl) are refused
before the source is asked."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from padhoc_core.services import queries as queries_service

from .conftest import World
from .flows import demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db

DEFINITION = {"where": [{"field": "country", "in": ["NL", "BE"]}], "columns": ["tier"]}


async def _token(world: World, ws: str) -> str:
    created = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "budget", "purposes": ["marketing"]},
        )
    )
    return str(created["token"])


async def test_failed_attempts_count_and_concurrent_ones_queue(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = await demo_workspace(world, demo_connection, "attempt budgets")
    base = f"/api/v1/workspaces/{demo['ws']}"
    limits = {"rate_limit_snapshots_per_hour": 2, "rate_limit_previews_per_hour": 2}
    ok(await world.client.patch(base, json={"settings": limits}))
    counted = {"n": 0}
    original = queries_service.count_with_cell_key

    def counting(*args: Any, **kwargs: Any) -> tuple[int, int]:
        counted["n"] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(queries_service, "count_with_cell_key", counting)

    # A ttl Padhoc refuses anyway is refused before the source counts anything.
    token = await _token(world, demo["ws"])
    for _ in range(3):
        result = await mcp_call(
            world,
            token,
            "create_snapshot",
            {
                "source": "demo-club",
                "purpose": "marketing",
                "definition": DEFINITION,
                "ttl_days": 0,
            },
        )
        assert "ttl_days must be between" in result["error"]
    assert counted["n"] == 0

    # A list above the source's row limit is counted, refused, and still uses the budget.
    original_max = ok(await world.client.get(f"{base}/sources/demo-club"))["max_rows"]
    ok(await world.client.patch(f"{base}/sources/demo-club", json={"max_rows": 1}))
    token = await _token(world, demo["ws"])
    body = {"source_id": "demo-club", "purpose": "marketing", "definition": DEFINITION}
    async with world.agent(token) as agent:
        for _ in range(2):
            err(await agent.post(f"{base}/preview", json=body), 422, "row_limit_exceeded")
        err(await agent.post(f"{base}/preview", json=body), 429, "rate_limited")
    assert counted["n"] == 2
    ok(await world.client.patch(f"{base}/sources/demo-club", json={"max_rows": original_max}))
    events = ok(await world.client.get(f"{base}/audit", params={"action": "preview_query"}))
    assert len(events["items"]) == 2, "both attempts are in the audit log"

    # Six at once against a budget of two: two run, four wait their turn and are refused.
    token = await _token(world, demo["ws"])
    async with world.agent(token) as agent:
        answers = await asyncio.gather(
            *(agent.post(f"{base}/preview", json=body) for _ in range(6))
        )
    assert sorted(a.status_code for a in answers) == [200, 200, 429, 429, 429, 429]
