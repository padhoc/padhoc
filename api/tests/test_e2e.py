"""The whole chain through the HTTP API: setup, catalog, source, preview, snapshot, approval,
grant, deletion request, expiry. Jobs run in-process between steps."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pyarrow.parquet as pq
import pytest

from padhoc import MembershipIndex, verify_signature
from padhoc_core.storage import snapshot_prefix

from .conftest import ROOT, World

pytestmark = pytest.mark.db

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
    published = ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish"))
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


async def _wait_sealed(
    agent: httpx.AsyncClient, world: World, ws: str, snapshot_id: str
) -> dict[str, Any]:
    await world.drain()
    snapshot = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot_id}"))
    assert snapshot["status"] == "sealed", snapshot.get("error")
    return snapshot


async def test_discovery_and_preview(world: World, setup: dict[str, Any]) -> None:
    ws = setup["ws"]
    async with world.agent(setup["agent"]) as agent:
        me = ok(await agent.get("/api/v1/me"))
        assert me["kind"] == "token" and me["workspace"]["id"] == ws
        sources = ok(await agent.get(f"/api/v1/workspaces/{ws}/sources"))["items"]
        assert [s["slug"] for s in sources] == ["demo-club"] and "connection" not in sources[0]
        described = ok(await agent.get(f"/api/v1/workspaces/{ws}/sources/demo-club/describe"))
        assert [d["name"] for d in described["catalog"]["datasets"]] == [
            "marketing_contacts",
            "fan_orders",
        ], "service_contacts is hidden: the token is scoped to marketing+analysis"
        dataset = ok(
            await agent.get(
                f"/api/v1/workspaces/{ws}/sources/demo-club/datasets/marketing_contacts"
            )
        )
        assert any(
            c["name"] == "internal_score" and c["exportable"] is False for c in dataset["columns"]
        )
        err(
            await agent.get(f"/api/v1/workspaces/{ws}/sources/demo-club/datasets/nope"),
            404,
            "unknown_dataset",
        )

        body = err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "query": "SELECT email, internal_score FROM marketing_contacts",
                    "purpose": "marketing",
                },
            ),
            422,
            "query_rejected",
        )
        assert body["details"]["problems"][0]["code"] == "column_not_exportable"
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "query": "SELECT email FROM service_contacts",
                    "purpose": "service",
                },
            ),
            403,
            "purpose_not_allowed",
        )

        preview = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={"source_id": "demo-club", "query": QUERY, "purpose": "marketing"},
            )
        )
        assert preview["estimated_rows"] > 1000 and preview["report"]["based_on_sample"] is True
        assert preview["report"]["examples"][0]["email"].startswith("f***@")
        assert preview["report"]["examples"][0]["first_name"].endswith("***")
        assert set(preview["report"]["distributions"]) >= {"country", "tier", "_email_domain"}
        assert "padhoc.marketing_contacts" in preview["query"]["resolved"]


async def test_previews_answer_no_question_about_one_person(
    world: World, setup: dict[str, Any]
) -> None:
    ws = setup["ws"]

    async def preview(query: str) -> httpx.Response:
        return await agent.post(
            f"/api/v1/workspaces/{ws}/preview",
            json={"source_id": "demo-club", "query": query, "purpose": "marketing"},
        )

    async with world.agent(setup["agent"]) as agent:
        body = err(
            await preview(
                "SELECT email FROM marketing_contacts WHERE email = 'fan1@example.org' AND internal_score > 0.7"
            ),
            422,
            "query_rejected",
        )
        assert [p["code"] for p in body["details"]["problems"]] == ["sensitive_filter"]

        small = ok(await preview("SELECT email FROM marketing_contacts WHERE fan_id <= 3"))
        assert small["estimated_rows"] is None and small["estimated_rows_fewer_than"] == 5
        assert small["report"]["rows"]["count"] is None
        assert small["report"]["suppressed"] is True and small["report"]["examples"] == []

        renamed = ok(
            await preview("SELECT email, first_name AS fn, tier FROM marketing_contacts LIMIT 50")
        )
        assert renamed["report"]["examples"][0]["fn"].endswith("***")
        assert "fn" not in renamed["report"]["distributions"]


async def test_snapshot_lifecycle_and_grant(world: World, setup: dict[str, Any]) -> None:
    ws, client = setup["ws"], world.client
    async with world.agent(setup["agent"]) as agent, world.agent(setup["service"]) as consumer:
        created = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "query": QUERY,
                    "purpose": "marketing",
                    "ttl_days": 2,
                },
                headers={"Idempotency-Key": "k1"},
            ),
            202,
        )
        assert created["status"] == "queued" and created["number"] >= 1
        again = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "query": QUERY,
                    "purpose": "marketing",
                    "ttl_days": 2,
                },
                headers={"Idempotency-Key": "k1"},
            ),
            202,
        )
        assert again["id"] == created["id"], "idempotency key returns the same snapshot"
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "query": QUERY,
                    "purpose": "marketing",
                    "ttl_days": 99,
                },
            ),
            422,
            "validation_failed",
        )

        snapshot = await _wait_sealed(agent, world, ws, created["id"])
        assert (
            snapshot["rows"]["count"] > 1000
            and snapshot["rows"]["invalid"] > 0
            and snapshot["rows"]["duplicates"] > 0
        )
        assert snapshot["fingerprint"].startswith("sha256:")
        assert snapshot["report"]["examples"][0]["email"].startswith("f***@")
        assert "manifest" not in snapshot, (
            "tokens never get the raw manifest from the report endpoint"
        )
        by_number = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot['number']}"))
        assert by_number["id"] == snapshot["id"]

        prefix = snapshot_prefix(ws, snapshot["id"])
        stored_manifest = json.loads(world.storage.get_bytes(prefix + "manifest.json"))
        stored_signature = json.loads(world.storage.get_bytes(prefix + "signature.json"))
        public_key = ok(await client.get(f"/api/v1/workspaces/{ws}/public-key"))["public_key"]
        assert (
            verify_signature(stored_manifest, stored_signature, public_key=public_key)
            == snapshot["fingerprint"]
        )
        assert stored_manifest["rows"]["count"] == snapshot["rows"]["count"]

        child = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "query": QUERY + " AND tier <> 'bronze'",
                    "purpose": "marketing",
                    "parent_id": snapshot["id"],
                },
            ),
            202,
        )
        child = await _wait_sealed(agent, world, ws, child["id"])
        diff = child["report"]["diff"]
        assert diff["parent_id"] == snapshot["id"] and diff["removed"] > 0 and diff["added"] == 0
        listed = ok(
            await agent.get(f"/api/v1/workspaces/{ws}/snapshots", params={"status": "sealed"})
        )["items"]
        assert {s["id"] for s in listed} >= {snapshot["id"], child["id"]}

        # --- delivery needs a human -------------------------------------------------------
        destinations = ok(await agent.get(f"/api/v1/workspaces/{ws}/destinations"))["items"]
        assert "config" not in destinations[0] and {d["slug"] for d in destinations} == {
            "rondo",
            "auto",
        }
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={"snapshot_id": snapshot["id"], "destination": "nope", "list_name": "x"},
            ),
            404,
            "unknown_destination",
        )
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": snapshot["id"],
                    "destination": "rondo",
                    "list_name": "Active NL/BE",
                },
            ),
            202,
        )
        assert (
            delivery["status"] == "pending_approval" and delivery["approval"]["status"] == "pending"
        )
        err(
            await consumer.post(
                f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}/grants", json={}
            ),
            403,
            "not_approved",
        )
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/approvals/{delivery['approval']['id']}/approve", json={}
            ),
            403,
            "forbidden",
        )

        inbox = ok(await client.get(f"/api/v1/workspaces/{ws}/inbox"))
        assert inbox["unread"] >= 1 and inbox["pending_approvals"] == 1
        assert (
            inbox["items"][0]["type"] == "approval_requested"
            and "@" not in inbox["items"][0]["body"]
        )
        pending = ok(await client.get(f"/api/v1/workspaces/{ws}/approvals"))["items"]
        assert (
            len(pending) == 1
            and pending[0]["snapshot"]["rows"]["count"] == snapshot["rows"]["count"]
        )
        approval_id = pending[0]["approval"]["id"]
        assert (
            await client.post(
                f"/api/v1/workspaces/{ws}/approvals/{approval_id}/approve",
                content="x",
                headers={"content-type": "text/plain"},
            )
        ).status_code == 403
        decided = ok(
            await client.post(
                f"/api/v1/workspaces/{ws}/approvals/{approval_id}/approve", json={"comment": "ok"}
            )
        )
        assert (
            decided["approval"]["status"] == "approved" and decided["delivery_status"] == "approved"
        )
        err(
            await client.post(f"/api/v1/workspaces/{ws}/approvals/{approval_id}/approve", json={}),
            409,
            "approval_not_pending",
        )

        # --- grant ------------------------------------------------------------------------
        grant = ok(
            await consumer.post(
                f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}/grants", json={}
            )
        )
        assert grant["fingerprint"] == snapshot["fingerprint"] and grant["public_key"] == public_key
        assert {f["path"] for f in grant["files"]} == {"data/part-00000.parquet", "membership.bin"}
        assert all(f["url"].startswith("memory://") for f in grant["files"])
        assert (
            verify_signature(grant["manifest"], grant["signature"], public_key=public_key)
            == grant["fingerprint"]
        )
        delivered = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
        assert delivered["status"] == "delivered"
        err(
            await consumer.post(f"/api/v1/workspaces/{ws}/snapshots/{child['id']}/grants", json={}),
            403,
            "not_approved",
        )

        audit = ok(await client.get(f"/api/v1/workspaces/{ws}/audit", params={"limit": 200}))[
            "items"
        ]
        actions = {a["action"] for a in audit}
        assert {
            "snapshot.create",
            "snapshot.sealed",
            "delivery.requested",
            "approval.approved",
            "grant.issued",
            "delivery.delivered",
            "preview_query",
        } <= actions
        grant_event = next(a for a in audit if a["action"] == "grant.issued")
        assert (
            grant_event["details"]["fingerprint"] == snapshot["fingerprint"]
            and grant_event["actor_type"] == "token"
        )
        setup["snapshot"] = snapshot
        setup["child"] = child


async def test_auto_approval(world: World, setup: dict[str, Any]) -> None:
    ws = setup["ws"]
    async with world.agent(setup["agent"]) as agent, world.agent(setup["auto_service"]) as consumer:
        created = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={
                    "source_id": "demo-club",
                    "query": "SELECT fan_id, email, tier FROM marketing_contacts WHERE {{segment:gold_tier}}",
                    "purpose": "analysis",
                },
            ),
            202,
        )
        snapshot = await _wait_sealed(agent, world, ws, created["id"])
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={"snapshot_id": snapshot["id"], "destination": "auto", "list_name": "gold"},
            ),
            202,
        )
        assert delivery["status"] == "approved" and delivery["approval"]["auto"] is True
        grant = ok(
            await consumer.post(
                f"/api/v1/workspaces/{ws}/snapshots/{snapshot['id']}/grants", json={}
            )
        )
        assert grant["manifest"]["purpose"] == "analysis"


async def test_marketing_to_auto_destination_still_needs_a_human(
    world: World, setup: dict[str, Any]
) -> None:
    ws = setup["ws"]
    async with world.agent(setup["agent"]) as agent:
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": setup["snapshot"]["id"],
                    "destination": "auto",
                    "list_name": "needs approval",
                },
            ),
            202,
        )
        assert delivery["status"] == "pending_approval", (
            "auto-approval is per purpose; marketing is not covered"
        )
        rejected = ok(
            await world.client.post(
                f"/api/v1/workspaces/{ws}/approvals/{delivery['approval']['id']}/reject",
                json={"comment": "no"},
            )
        )
        assert rejected["delivery_status"] == "rejected"


async def test_deletion_request_derives_child_and_logs_delivered(
    world: World, setup: dict[str, Any]
) -> None:
    ws, client = setup["ws"], world.client
    public_key = ok(await client.get(f"/api/v1/workspaces/{ws}/public-key"))["public_key"]
    # fan2 has consent (2*31 % 10 = 2 < 7), country from (2*13)%10 -> index 7 -> 'BE' with events -> likely in the snapshot
    request = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/deletion-requests",
            json={"key": "FAN2@example.org", "key_type": "email"},
        ),
        202,
    )
    assert request["masked_key"] == "f***@example.org"
    await world.drain()
    done = ok(await client.get(f"/api/v1/workspaces/{ws}/deletion-requests/{request['id']}"))
    assert done["status"] == "done"
    actions = {m["snapshot_id"]: m["action"] for m in done["matches"]}
    assert actions.get(setup["snapshot"]["id"]) == "logged_delivered"
    assert actions.get(setup["child"]["id"]) == "derive_child"

    async with world.agent(setup["agent"]) as agent:
        parent = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{setup['child']['id']}"))
        assert parent["superseded_by_id"], "the undelivered child got a derived successor"
        derived = ok(
            await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{parent['superseded_by_id']}")
        )
        assert derived["status"] == "sealed" and derived["derivation"]["type"] == "remove_keys"
        assert derived["rows"]["count"] == parent["rows"]["count"] - 1
        assert derived["report"]["diff"]["removed"] == 1
        prefix = snapshot_prefix(ws, derived["id"])
        manifest = json.loads(world.storage.get_bytes(prefix + "manifest.json"))
        assert verify_signature(
            manifest,
            json.loads(world.storage.get_bytes(prefix + "signature.json")),
            public_key=public_key,
        )
        index = MembershipIndex.from_bytes(world.storage.get_bytes(prefix + "membership.bin"))
        assert len(index) == derived["rows"]["count"]
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={"snapshot_id": parent["id"], "destination": "rondo", "list_name": "stale"},
            ),
            409,
            "snapshot_superseded",
        )


async def test_expiry_cleanup_keeps_proof(world: World, setup: dict[str, Any]) -> None:
    ws = setup["ws"]
    from sqlalchemy import update

    from padhoc_core.db.models import Snapshot

    snapshot_id = setup["snapshot"]["id"]
    async with world.app.state.database.session() as session:
        await session.execute(
            update(Snapshot)
            .where(Snapshot.id == snapshot_id)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()
    import padhoc_worker.tasks as tasks

    counts = await tasks.cleanup(timestamp=0)
    assert counts["expired"] >= 1
    prefix = snapshot_prefix(ws, snapshot_id)
    keys = world.storage.list_keys(prefix)
    assert (
        prefix + "manifest.json" in keys
        and prefix + "signature.json" in keys
        and prefix + "membership.bin" in keys
    )
    assert not any("/data/" in key for key in keys), "Parquet files are gone, proof stays"
    async with world.agent(setup["agent"]) as agent, world.agent(setup["service"]) as consumer:
        expired = ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots/{snapshot_id}"))
        assert expired["status"] == "expired" and expired["data_deleted_at"]
        err(
            await consumer.post(f"/api/v1/workspaces/{ws}/snapshots/{snapshot_id}/grants", json={}),
            409,
            "snapshot_not_sealed",
        )


async def test_rate_limit_and_scopes(world: World, setup: dict[str, Any]) -> None:
    ws, client = setup["ws"], world.client
    limited = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/tokens",
            json={
                "kind": "agent",
                "name": "limited",
                "purposes": ["service"],
                "source_ids": [setup["source"]["id"]],
            },
        )
    )["token"]
    ok(
        await client.patch(
            f"/api/v1/workspaces/{ws}", json={"settings": {"rate_limit_previews_per_hour": 2}}
        )
    )
    async with world.agent(limited) as agent:
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "query": "SELECT email FROM marketing_contacts",
                    "purpose": "marketing",
                },
            ),
            403,
            "purpose_not_allowed",
        )
        for _ in range(
            2
        ):  # rejected previews never touch data and do not count; successful ones do
            ok(
                await agent.post(
                    f"/api/v1/workspaces/{ws}/preview",
                    json={
                        "source_id": "demo-club",
                        "query": "SELECT email FROM service_contacts",
                        "purpose": "service",
                    },
                )
            )
        err(
            await agent.post(
                f"/api/v1/workspaces/{ws}/preview",
                json={
                    "source_id": "demo-club",
                    "query": "SELECT email FROM service_contacts",
                    "purpose": "service",
                },
            ),
            429,
            "rate_limited",
        )
    ok(
        await client.patch(
            f"/api/v1/workspaces/{ws}", json={"settings": {"rate_limit_previews_per_hour": None}}
        )
    )


async def test_members_sessions_and_notifications(world: World, setup: dict[str, Any]) -> None:
    ws, client = setup["ws"], world.client
    viewer = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/members",
            json={
                "email": "viewer@example.org",
                "name": "V",
                "role": "viewer",
                "password": "viewer-password-1",
            },
        )
    )
    assert viewer["created"] is True
    err(
        await client.patch(
            f"/api/v1/workspaces/{ws}/members/{json.loads(json.dumps(ok(await client.get('/api/v1/auth/me'))['user']['id']))}",
            json={"role": "viewer"},
        ),
        422,
        "validation_failed",
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.app), base_url="http://test"
    ) as other:
        err(await other.get(f"/api/v1/workspaces/{ws}"), 401, "unauthenticated")
        err(
            await other.post(
                "/api/v1/auth/login", json={"email": "viewer@example.org", "password": "wrong"}
            ),
            401,
            "invalid_credentials",
        )
        ok(
            await other.post(
                "/api/v1/auth/login",
                json={"email": "viewer@example.org", "password": "viewer-password-1"},
            )
        )
        assert ok(await other.get(f"/api/v1/workspaces/{ws}"))["role"] == "viewer"
        err(
            await other.post(f"/api/v1/workspaces/{ws}/purposes", json={"slug": "x", "name": "x"}),
            403,
            "forbidden",
        )
        pending = ok(
            await other.get(f"/api/v1/workspaces/{ws}/approvals", params={"status": "approved"})
        )["items"]
        assert pending, "viewers can read decisions"
        err(
            await other.post(
                f"/api/v1/workspaces/{ws}/approvals/{pending[0]['approval']['id']}/approve", json={}
            ),
            403,
            "forbidden",
        )
        ok(await other.post("/api/v1/auth/logout", json={}))
        after = await other.get(f"/api/v1/workspaces/{ws}")
        assert after.status_code == 401 and after.json()["error"]["code"] in (
            "unauthenticated",
            "session_expired",
        )

    prefs = ok(await client.get(f"/api/v1/workspaces/{ws}/notification-preferences"))["preferences"]
    assert prefs["approval_requested"] == ["email"]
    updated = ok(
        await client.put(
            f"/api/v1/workspaces/{ws}/notification-preferences",
            json={"preferences": {"approval_requested": []}},
        )
    )["preferences"]
    assert updated["approval_requested"] == []
    channel = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/channels",
            json={
                "type": "webhook",
                "name": "n8n",
                "url": "https://hooks.example.org/padhoc",
                "secret": "s3cret",
            },
        )
    )
    assert channel["config"]["url"].startswith("https://")
    err(
        await client.post(
            f"/api/v1/workspaces/{ws}/channels", json={"type": "slack", "url": "http://insecure"}
        ),
        422,
        "validation_failed",
    )
    marked = ok(await client.post(f"/api/v1/workspaces/{ws}/inbox/read", json={}))
    assert (
        marked["marked"] >= 1
        and ok(await client.get(f"/api/v1/workspaces/{ws}/inbox"))["unread"] == 0
    )


async def test_mcp_over_http(world: World, setup: dict[str, Any]) -> None:
    headers = {
        "Authorization": f"Bearer {setup['agent']}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    tools = await world.client.post(
        "/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert tools.status_code == 200
    names = [t["name"] for t in tools.json()["result"]["tools"]]
    assert names == [
        "list_sources",
        "describe_source",
        "get_dataset",
        "preview_query",
        "create_snapshot",
        "get_snapshot",
        "list_snapshots",
        "list_destinations",
        "deliver_snapshot",
        "get_delivery",
        "request_delivery_grant",
        "confirm_delivery",
        "propose_destination",
    ]
    assert not any(n in names for n in ("download", "approve", "grant"))
    assert not any("redeem" in n for n in names), "redeeming is REST-only, for the SDK"
    call = await world.client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "list_sources", "arguments": {}},
        },
    )
    result = call.json()["result"]
    assert (
        result.get("isError") is not True
        and result["structuredContent"]["sources"][0]["slug"] == "demo-club"
    )
    bad = await world.client.post(
        "/mcp",
        headers={**headers, "Authorization": "Bearer ph_agent_nope"},
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_sources", "arguments": {}},
        },
    )
    assert (
        bad.json()["result"]["isError"] is True
        and "unauthorized" in bad.json()["result"]["content"][0]["text"]
    )
    rejected = await world.client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "preview_query",
                "arguments": {
                    "source": "demo-club",
                    "query": "SELECT first_name FROM marketing_contacts",
                    "purpose": "marketing",
                },
            },
        },
    )
    text = rejected.json()["result"]["content"][0]["text"]
    assert (
        "key_column_missing" not in text
        and "key column 'email' must be in the output" in text
        and "hint" in text
    )


async def test_tokens_issued_before_the_rename_keep_working(
    world: World, setup: dict[str, Any]
) -> None:
    """Tokens minted while the project was called Sealpod start with ``sp_``; they stay valid."""
    import uuid

    from sqlalchemy import update

    from padhoc_core.crypto import hash_token
    from padhoc_core.db.engine import get_database
    from padhoc_core.db.models import ApiToken

    ws = setup["ws"]
    created = ok(
        await world.client.post(
            f"/api/v1/workspaces/{ws}/tokens", json={"kind": "agent", "name": "pre-rename"}
        )
    )
    assert created["token"].startswith("ph_agent_")
    legacy = "sp_" + created["token"].removeprefix("ph_")
    async with get_database().session() as session:
        await session.execute(
            update(ApiToken)
            .where(ApiToken.id == uuid.UUID(created["id"]))
            .values(token_hash=hash_token(legacy))
        )
        await session.commit()
    async with world.agent(legacy) as agent:
        ok(await agent.get(f"/api/v1/workspaces/{ws}/snapshots"))
    async with world.agent("sp_agent_unknown") as agent:
        assert (await agent.get(f"/api/v1/workspaces/{ws}/snapshots")).status_code == 401


# --- agent-carried deliveries (ADR 0009) -------------------------------------------------------
# In a workspace of their own. The agent's calls go to the REST endpoints behind the MCP tools
# (same service functions, same JSON). The canary: everything the agent receives is collected,
# and the test fails if any e-mail address from the snapshot, any hash from the rendition or
# any download URL appears in it. Only the SDK's redemption call returns URLs.

CARRY_QUERY = "SELECT email, first_name, tier FROM marketing_contacts WHERE {{segment:active_fan}} AND country = 'NL'"


class McpAgent:
    """The agent's tool calls, through the REST twins of the MCP tools, remembering everything
    the model would have seen."""

    def __init__(self, world: World, token: str, ws: str) -> None:
        self.world, self.token, self.ws = world, token, ws
        self.seen: list[str] = []

    async def call(self, name: str, /, **args: Any) -> dict[str, Any]:
        base = f"/api/v1/workspaces/{self.ws}"
        routes: dict[str, tuple[str, str, dict[str, Any] | None]] = {
            "create_snapshot": (
                "POST",
                "/snapshots",
                {
                    "source_id": args.get("source"),
                    "query": args.get("query"),
                    "purpose": args.get("purpose"),
                },
            ),
            "get_snapshot": ("GET", f"/snapshots/{args.get('snapshot_id')}", None),
            "list_destinations": ("GET", "/destinations", None),
            "deliver_snapshot": ("POST", "/deliveries", args),
            "get_delivery": ("GET", f"/deliveries/{args.get('delivery_id')}", None),
            "request_delivery_grant": ("POST", f"/deliveries/{args.get('delivery_id')}/grants", {}),
            "confirm_delivery": (
                "POST",
                f"/deliveries/{args.get('delivery_id')}/confirm",
                {k: v for k, v in args.items() if k != "delivery_id"},
            ),
            "propose_destination": ("POST", "/destinations/proposals", args),
        }
        method, path, body = routes[name]
        async with self.world.agent(self.token) as client:
            response = await client.request(method, base + path, json=body)
        self.seen.append(response.text)
        data = response.json()
        if response.status_code >= 400:
            return {"error": f"{data['error']['code']}: {data['error']['message']}"}
        if name == "list_destinations":
            return {"destinations": data["items"]}
        return dict(data)


@pytest.fixture(scope="session")
async def carry(
    world: World, setup: dict[str, Any], demo_connection: dict[str, Any]
) -> dict[str, Any]:
    client = world.client
    ws = ok(await client.post("/api/v1/workspaces", json={"name": "Carry club"}))["id"]
    template = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates",
            json={"name": "Fanalists", "slug": "fanalists", "views_schema": "padhoc"},
        )
    )
    draft = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/templates/{template['id']}/catalogs",
            json={"yaml": CATALOG_YAML},
        )
    )
    ok(await client.post(f"/api/v1/workspaces/{ws}/catalogs/{draft['id']}/publish"))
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
            },
        )
    )
    meta = ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Fans on Meta",
                "slug": "fans-meta",
                "type": "agent",
                "config": {"platform": "meta", "account": "act_1234567890"},
            },
        )
    )

    async def token(**body: Any) -> str:
        created = ok(
            await client.post(
                f"/api/v1/workspaces/{ws}/tokens", json={"kind": "agent", "name": "t", **body}
            )
        )
        return str(created["token"])

    return {
        "ws": ws,
        "meta": meta,
        "carrier": await token(carry_deliveries=True, purposes=["marketing"]),
        "plain": await token(purposes=["marketing"]),
        "capped": await token(max_delivery_rows=10, destination_ids=[meta["id"]]),
    }


async def _carry_sealed(world: World, agent: McpAgent) -> dict[str, Any]:
    created = await agent.call(
        "create_snapshot", source="demo-club", query=CARRY_QUERY, purpose="marketing"
    )
    assert created.get("status") == "queued", created
    await world.drain()
    snapshot = await agent.call("get_snapshot", snapshot_id=created["id"])
    assert snapshot["status"] == "sealed", snapshot
    return snapshot


async def test_agent_carries_an_approved_rendition_and_never_sees_a_row(
    world: World, carry: dict[str, Any]
) -> None:
    ws, client = carry["ws"], world.client
    agent = McpAgent(world, carry["carrier"], carry["ws"])
    snapshot = await _carry_sealed(world, agent)

    listed = (await agent.call("list_destinations"))["destinations"]
    meta = next(d for d in listed if d["slug"] == "fans-meta")
    assert meta["transport"] == "agent" and meta["agent"]["recipe"] == "meta_hashed_csv"

    delivery = await agent.call(
        "deliver_snapshot", snapshot_id=snapshot["id"], destination="fans-meta", list_name="NL"
    )
    assert delivery["status"] == "rendering" and delivery["approval"] is None
    early = await agent.call("request_delivery_grant", delivery_id=delivery["id"])
    assert "delivery_not_approved" in early["error"]

    await world.drain()
    pending = await agent.call("get_delivery", delivery_id=delivery["id"])
    rendition = pending["rendition"]
    assert pending["status"] == "pending_approval" and rendition["status"] == "sealed"
    assert rendition["hashed"] is True and rendition["header"] == ["EMAIL"]
    assert rendition["rows"] == snapshot["rows"]["count"]
    approval = pending["approval"]
    assert approval["fingerprint"] == rendition["fingerprint"] != snapshot["fingerprint"]

    detail = ok(await client.get(f"/api/v1/workspaces/{ws}/approvals/{approval['id']}"))
    assert detail["rendition"]["fingerprint"] == approval["fingerprint"]
    ok(await client.post(f"/api/v1/workspaces/{ws}/approvals/{approval['id']}/approve", json={}))
    approved = await agent.call("get_delivery", delivery_id=delivery["id"])
    assert approved["status"] == "approved", "Padhoc does not push to agent destinations"

    plain = McpAgent(world, carry["plain"], carry["ws"])
    refused = await plain.call("request_delivery_grant", delivery_id=delivery["id"])
    assert "carry_not_allowed" in refused["error"]

    grant = await agent.call("request_delivery_grant", delivery_id=delivery["id"])
    assert (
        grant["grant"].startswith("ph_grant_") and grant["rendition"]["rows"] == rendition["rows"]
    )

    # In the agent's sandbox: the SDK redeems over REST, never over MCP.
    redeem = f"/api/v1/workspaces/{ws}/grants/redeem"
    async with world.agent(carry["plain"]) as other:
        err(await other.post(redeem, json={"grant": grant["grant"]}), 403, "carry_not_allowed")
    async with world.agent(carry["carrier"]) as sandbox:
        redeemed = ok(await sandbox.post(redeem, json={"grant": grant["grant"]}))
        err(await sandbox.post(redeem, json={"grant": grant["grant"]}), 409, "grant_used")
    public_key = ok(await client.get(f"/api/v1/workspaces/{ws}/public-key"))["public_key"]
    assert (
        verify_signature(redeemed["manifest"], redeemed["signature"], public_key=public_key)
        == rendition["fingerprint"]
    )
    hashes: set[str] = set()
    for entry, file in zip(redeemed["manifest"]["files"], redeemed["files"], strict=True):
        data = world.storage.get_bytes(file["url"].removeprefix("memory://").split("?", 1)[0])
        assert hashlib.sha256(data).hexdigest() == entry["sha256"]
        rows = list(csv.reader(io.StringIO(data.decode())))
        assert rows[0] == ["EMAIL"]
        hashes.update(row[0] for row in rows[1:])
    assert len(hashes) == rendition["rows"]

    confirmed = await agent.call(
        "confirm_delivery",
        delivery_id=delivery["id"],
        outcome="delivered",
        platform_ref="aud_42",
        counts={"received": len(hashes), "matched": len(hashes) - 3},
    )
    assert confirmed["status"] == "delivered" and confirmed["carry"]["confirmed"] is True
    assert confirmed["result"]["confirmation"]["rows_sent"] == len(hashes)

    # The canary: nothing the model saw contains a row, a hash or a download URL.
    prefix = snapshot_prefix(ws, snapshot["id"])
    emails: set[str] = set()
    for entry in json.loads(world.storage.get_bytes(prefix + "manifest.json"))["files"]:
        table = pq.read_table(io.BytesIO(world.storage.get_bytes(prefix + entry["path"])))
        emails.update(table.column("email").to_pylist())
    assert len(emails) == snapshot["rows"]["count"]
    transcript = "\n".join(agent.seen + plain.seen)
    assert not [e for e in emails if e in transcript], "an e-mail address reached the model"
    assert not [h for h in hashes if h in transcript], "a hashed key reached the model"
    assert "memory://" not in transcript

    audit = ok(await client.get(f"/api/v1/workspaces/{ws}/audit", params={"limit": 200}))["items"]
    assert {"rendition.sealed", "grant.issued", "grant.redeemed", "delivery.confirmed"} <= {
        a["action"] for a in audit
    }


async def test_proposed_destinations_and_delivery_scopes(
    world: World, carry: dict[str, Any]
) -> None:
    ws, client = carry["ws"], world.client
    agent = McpAgent(world, carry["carrier"], carry["ws"])
    proposed = await agent.call(
        "propose_destination",
        name="Fans on Klaviyo",
        platform="klaviyo",
        account="list_ABC",
        note="the club moved its newsletter",
    )
    assert proposed["state"] == "proposed" and proposed["enabled"] is False
    slugs = {d["slug"] for d in (await agent.call("list_destinations"))["destinations"]}
    assert "fans-on-klaviyo" not in slugs
    snapshot = await _carry_sealed(world, agent)
    refused = await agent.call(
        "deliver_snapshot", snapshot_id=snapshot["id"], destination="fans-on-klaviyo", list_name="x"
    )
    assert "destination_not_active" in refused["error"]

    ok(await client.post(f"/api/v1/workspaces/{ws}/destinations/fans-on-klaviyo/activate"))
    delivery = await agent.call(
        "deliver_snapshot", snapshot_id=snapshot["id"], destination="fans-on-klaviyo", list_name="x"
    )
    assert delivery["status"] == "rendering"
    await world.drain()
    rendered = await agent.call("get_delivery", delivery_id=delivery["id"])
    assert rendered["rendition"]["header"] == ["email"] and rendered["rendition"]["hashed"] is False

    capped = McpAgent(world, carry["capped"], carry["ws"])
    too_many = await capped.call(
        "deliver_snapshot", snapshot_id=snapshot["id"], destination="fans-meta", list_name="x"
    )
    assert "row_cap_exceeded" in too_many["error"]
    elsewhere = await capped.call(
        "deliver_snapshot", snapshot_id=snapshot["id"], destination="fans-on-klaviyo", list_name="x"
    )
    assert "destination_not_allowed" in elsewhere["error"]
