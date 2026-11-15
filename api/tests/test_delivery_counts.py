"""Exact counts after approval (ADR 0013): a Padhoc-run transport reports how many contacts it
created, and that number would undo the snapshot's perturbation. A token reads the snapshot's
perturbed count in its place and no other number the platform returned; a person reads them
exact. The platform is stubbed: nothing leaves the test."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from padhoc_core.destinations import resend
from padhoc_core.services.delivery_views import agent_result

from .conftest import World
from .flows import QUERY, _wait_sealed, demo_workspace, ok

FAILED = 2


@pytest.mark.db
async def test_a_token_reads_transport_counts_perturbed(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[int] = []

    def push_contacts(
        api_base: str, api_key: str, audience_id: str, contacts: Iterable[dict[str, Any]]
    ) -> dict[str, int]:
        sent.append(sum(1 for _ in contacts))
        return {"created": sent[-1] - FAILED, "failed": FAILED}

    monkeypatch.setattr(resend, "check_audience", lambda *_: {"audience": "Newsletter", "ok": True})
    monkeypatch.setattr(resend, "push_contacts", push_contacts)

    created = await demo_workspace(world, demo_connection, "Transport counts club")
    ws, client = created["ws"], world.client
    ok(
        await client.post(
            f"/api/v1/workspaces/{ws}/destinations",
            json={
                "name": "Newsletter",
                "slug": "newsletter",
                "type": "resend",
                "config": {"audience_id": "aud_test"},
                "credentials": {"api_key": "re_test"},
            },
        )
    )
    async with world.agent(created["agent"]) as agent:
        queued = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/snapshots",
                json={"source_id": "demo-club", "query": QUERY, "purpose": "marketing"},
            ),
            202,
        )
        snapshot = await _wait_sealed(agent, world, ws, queued["id"])
        delivery = ok(
            await agent.post(
                f"/api/v1/workspaces/{ws}/deliveries",
                json={
                    "snapshot_id": snapshot["id"],
                    "destination": "newsletter",
                    "list_name": "Active NL and BE",
                },
            ),
            202,
        )
        await world.drain()
        pending = ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
        assert pending["status"] == "pending_approval"
        ok(
            await client.post(
                f"/api/v1/workspaces/{ws}/approvals/{pending['approval']['id']}/approve", json={}
            )
        )
        await world.drain()
        seen = [ok(await agent.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))]
        seen += ok(
            await agent.get(
                f"/api/v1/workspaces/{ws}/deliveries", params={"snapshot_id": snapshot["id"]}
            )
        )["items"]

    person = ok(await client.get(f"/api/v1/workspaces/{ws}/deliveries/{delivery['id']}"))
    assert person["status"] == "delivered"
    assert person["result"]["resend"] == {"created": sent[0] - FAILED, "failed": FAILED}
    assert person["rendition"]["rows"] == sent[0]
    agent_rows = snapshot["rows"]["count"]
    assert agent_rows is not None and snapshot["report"]["perturbed"] is True
    for view in seen:
        assert view["status"] == "delivered"
        assert view["result"] == {"resend": {"created": agent_rows, "failed": None}}
        assert view["rendition"]["rows"] == agent_rows


def test_identifiers_and_statuses_stay_and_other_numbers_go() -> None:
    """The shapes a Brevo import and an agent-carried delivery leave in ``result``."""
    result = {
        "remote_check": {"ok": True, "attributes_checked": ["FIRSTNAME"]},
        "brevo_list_id": 17,
        "brevo_process_id": "88",
        "rows": 1234,
        "rendition_fingerprint": "sha256:abc",
        "process": {"id": 88, "status": "completed", "info": {"total": 1234, "invalid": 3}},
        "callback": {"procId": 88, "imported": 1231, "lists": [{"listId": 17, "count": 1231}]},
        "fetches": 2,
        "first_fetched_at": "2026-11-15T09:00:00+00:00",
        "confirmation": {
            "outcome": "delivered",
            "platform_ref": "aud_42",
            "counts": {"received": 1234, "matched": 1100},
            "rows_sent": 1234,
            "note": None,
        },
    }
    assert agent_result(result, 1236) == {
        "brevo_list_id": 17,
        "brevo_process_id": "88",
        "rows": 1236,
        "rendition_fingerprint": "sha256:abc",
        "process": {"id": 88, "status": "completed", "info": {"total": None, "invalid": None}},
        "callback": {"procId": 88, "imported": None, "lists": [{"listId": 17, "count": None}]},
        "fetches": 2,
        "first_fetched_at": "2026-11-15T09:00:00+00:00",
        "confirmation": {
            "outcome": "delivered",
            "platform_ref": "aud_42",
            # The agent's own report: it carried the file and counted it itself (ADR 0009).
            "counts": {"received": 1234, "matched": 1100},
            "rows_sent": 1236,
            "note": None,
        },
    }
    assert agent_result(result, None)["rows"] is None, "no agent view: withheld"
    assert agent_result(None, 5) == {}
