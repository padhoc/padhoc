"""Shared steps for the API tests: response helpers and the session-wide setup (first admin,
catalog, demo source, destinations, tokens). ``conftest`` registers ``setup`` as a fixture."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from .conftest import ROOT, World

CATALOG_YAML = (ROOT / "examples" / "fanalists-demo" / "catalog.yaml").read_text("utf-8")
QUERY = "SELECT email, first_name, country, tier FROM marketing_contacts WHERE {{segment:active_fan}} AND country IN ('NL','BE')"


def ok(response: httpx.Response, status: int = 200) -> Any:
    assert response.status_code == status, (
        f"{response.request.method} {response.request.url} -> {response.status_code}: {response.text[:400]}"
    )
    return response.json()


def err(response: httpx.Response, status: int, code: str) -> Any:
    assert response.status_code == status, (
        f"expected {status}, got {response.status_code}: {response.text[:400]}"
    )
    body = response.json()["error"]
    assert body["code"] == code, body
    return body


@pytest.fixture(scope="session")
async def setup(world: World, demo_connection: dict[str, Any]) -> dict[str, Any]:
    client = world.client
    assert ok(await client.get("/api/v1/auth/status"))["needs_setup"] is True
    err(
        await client.post(
            "/api/v1/auth/setup", json={"token": "wrong", "email": "a@b.co", "password": "x" * 12}
        ),
        401,
        "invalid_setup_token",
    )
    me = ok(
        await client.post(
            "/api/v1/auth/setup",
            json={
                "token": world.setup_token,
                "email": "Owner@Example.org",
                "name": "Owner",
                "password": "correct-horse-battery",
                "workspace_name": "Test club",
            },
        )
    )
    ws = me["workspace"]["id"]
    assert me["workspace"]["role"] == "owner"
    assert ok(await client.get("/api/v1/auth/status"))["needs_setup"] is False

    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "Fanalists", "slug": "fanalists", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs",
            json={"yaml": CATALOG_YAML, "notes": "v1"},
        )
    )
    assert draft["status"] == "draft" and "marketing_contacts" in draft["datasets"]
    err(
        await client.post(
            f"/api/v1/workspaces/{ws}/preview",
            json={"source_id": "nope", "query": "SELECT 1", "purpose": "marketing"},
        ),
        404,
        "unknown_source",
    )
    published = ok(
        await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={})
    )
    assert published["status"] == "published"

    probe = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/sources/test-connection",
            json={"connection": demo_connection, "statement_timeout_ms": 5000},
        )
    )
    assert probe["ok"] and probe["has_padhoc_schema"]
    source = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/sources",
            json={
                "template_id": template["id"],
                "name": "Demo club",
                "slug": "demo-club",
                "connection": demo_connection,
                "key_column": "email",
                "key_type": "email",
                "default_ttl_days": 3,
                # The tests of ADR 0001-0012 send agent SQL; test_definitions covers the default.
                "agent_sql": True,
            },
        )
    )
    assert source["connection"]["host"] == demo_connection["host"] and "password" not in json.dumps(
        source
    )

    rondo = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Rondo",
                "slug": "rondo",
                "type": "pull",
                "config": {"description": "pull"},
            },
        )
    )
    auto = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Auto analytics",
                "slug": "auto",
                "type": "pull",
                "config": {},
                "auto_approve": [{"purpose": "analysis", "max_rows": 100000}],
            },
        )
    )
    err(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={"name": "Bad", "type": "brevo", "config": {}, "credentials": None},
        ),
        422,
        "validation_failed",
    )

    agent = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "claude", "purposes": ["marketing", "analysis"]},
        )
    )
    assert agent["token"].startswith("ph_agent_")
    service = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "service", "name": "rondo-service", "destination_id": rondo["id"]},
        )
    )
    auto_service = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "service", "name": "auto-service", "destination_id": auto["id"]},
        )
    )
    err(
        await client.post(f"/api/v1/workspaces/{ws}/tokens", json={"kind": "service", "name": "x"}),
        422,
        "validation_failed",
    )
    return {
        "ws": ws,
        "source": source,
        "agent": agent["token"],
        "service": service["token"],
        "auto_service": auto_service["token"],
        "rondo": rondo,
        "auto": auto,
        "template": template,
    }


async def mcp_call(
    world: World, token: str, tool: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    """Call one MCP tool as ``token``. Returns its structured result; a tool error is
    ``{"error": <text>}``."""
    response = await world.client.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": arguments},
        },
    )
    result = ok(response)["result"]
    if result.get("isError"):
        return {"error": result["content"][0]["text"]}
    return dict(result["structuredContent"])


async def _wait_sealed(
    agent: httpx.AsyncClient, world: World, ws: str, snapshot_id: str
) -> dict[str, Any]:
    await world.drain()
    snapshot = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot_id}"))
    assert snapshot["status"] == "sealed", snapshot.get("error")
    return snapshot


async def demo_workspace(
    world: World,
    demo_connection: dict[str, Any],
    name: str,
    *,
    agent_sql: bool = True,
    catalog: str = CATALOG_YAML,
    **token: Any,
) -> dict[str, Any]:
    """A fresh workspace with the demo catalog (or ``catalog``) and source, plus an agent token,
    for tests that must not see each other's destinations and deliveries. Needs ``setup`` to
    have run."""
    client = world.client
    ws = ok(await client.post("/api/v1/workspaces", json={"name": name}))["id"]
    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "Fanalists", "slug": "fanalists", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs",
            json={"yaml": catalog},
        )
    )
    ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish", json={}))
    ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/sources",
            json={
                "template_id": template["id"],
                "name": "Demo club",
                "slug": "demo-club",
                "connection": demo_connection,
                "key_column": "email",
                "key_type": "email",
                "default_ttl_days": 3,
                "agent_sql": agent_sql,
            },
        )
    )
    agent = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={"kind": "agent", "name": "agent", "purposes": ["marketing"], **token},
        )
    )
    return {"ws": ws, "agent": agent["token"], "template": template}
