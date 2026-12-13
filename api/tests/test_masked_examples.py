"""Examples stay masked however an agent's SQL slices a PII column.

The masks show the first character of a PII value, and the first character and domain of an
e-mail key. So a column computed from PII shows nothing in examples: masked one column at a
time, fourteen one-character columns spelled out whole addresses. And a column named like a
PII or key column must be that column as it is, or each preview would put the next character
under the mask."""

from __future__ import annotations

import re
from typing import Any

import psycopg
import pytest

from .conftest import World
from .flows import _wait_sealed, demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db

CHARACTERS = [f"c{i:02d}" for i in range(2, 15)]
SPLIT = "SELECT email, first_name, " + ", ".join(
    f"SUBSTRING(email, {i}, 1) AS c{i:02d}" for i in range(2, 15)
)
SPLIT += " FROM marketing_contacts ORDER BY email"
FIRST_CHARACTER = re.compile(r"^.\*\*\*$|^∅$")


def _real_addresses(demo_connection: dict[str, Any]) -> set[str]:
    with psycopg.connect(**demo_connection) as conn:
        return {
            str(e).lower() for (e,) in conn.execute("SELECT email FROM padhoc.marketing_contacts")
        }


def _spelled_out(example: dict[str, Any]) -> str:
    """The audit's reassembly: first character and domain from the key, the rest per column."""
    local, domain = example["email"].split("***@")
    for name in CHARACTERS:
        if example[name].startswith("@"):
            break
        local += example[name][:1]
    return f"{local}@{domain}"


def _assert_hidden(examples: list[dict[str, Any]], real: set[str]) -> None:
    assert examples, "the list is above k: examples are shown"
    for example in examples:
        assert {example[name] for name in CHARACTERS} == {"***"}, example
        assert _spelled_out(example) not in real
        assert FIRST_CHARACTER.match(example["first_name"]), "a catalog PII column keeps its mask"


async def test_one_character_columns_do_not_spell_out_an_address(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> None:
    real = _real_addresses(demo_connection)
    demo = await demo_workspace(world, demo_connection, "masked examples")
    ws = demo["ws"]
    preview = await mcp_call(
        world,
        demo["agent"],
        "preview_query",
        {"source": "demo-club", "purpose": "marketing", "query": SPLIT},
    )
    _assert_hidden(preview["report"]["examples"], real)

    # A sealed snapshot's reports, the agent's and the approver's, hide them the same way.
    async with world.agent(demo["agent"]) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": SPLIT, "purpose": "marketing"},
            ),
            202,
        )
        sealed = await _wait_sealed(agent, world, ws, queued["id"])
    _assert_hidden(sealed["report"]["examples"], real)
    exact = ok(await world.client.get(f"/api/v1/workspaces/{ws}/snapshots/{queued['id']}"))
    _assert_hidden(exact["report"]["examples"], real)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT SUBSTRING(email, 2) AS email FROM marketing_contacts",
        "SELECT email, reverse(first_name) AS first_name FROM marketing_contacts",
        "WITH a AS (SELECT email, SUBSTRING(first_name, 2) AS x FROM marketing_contacts) "
        "SELECT email, x AS first_name FROM a",
        "WITH a AS (SELECT SUBSTRING(email, 3) AS email FROM marketing_contacts) "
        "SELECT email FROM a",
    ],
)
async def test_a_column_named_like_pii_must_be_that_column(
    world: World, setup: dict[str, Any], query: str
) -> None:
    async with world.agent(setup["agent"]) as agent:
        body = err(
            await agent.post(
                f"/api/v1/workspaces/{setup['ws']}/preview",
                json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
            ),
            422,
            "query_rejected",
        )
    assert "sensitive_transform" in {p["code"] for p in body["details"]["problems"]}
