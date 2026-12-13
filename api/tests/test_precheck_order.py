"""deliver_snapshot checked a Brevo or Resend account with its stored key before it checked who
asked: a token scoped to another destination, a service token bound to one, a disabled
destination or an unsealed snapshot all made Padhoc send the key to the provider, and the
provider's error text came back to the token. The check now runs last, inside
request_delivery, and a token gets only its code."""

from __future__ import annotations

from typing import Any

import pytest

from padhoc_core.destinations import brevo
from padhoc_core.errors import DestinationError

from .conftest import World
from .flows import _wait_sealed, demo_workspace, err, mcp_call, ok

pytestmark = pytest.mark.db

QUERY = "SELECT email, first_name FROM marketing_contacts"


async def test_the_account_check_runs_only_for_an_authorized_delivery(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    demo = await demo_workspace(world, demo_connection, "precheck order")
    ws, owner = demo["ws"], world.client
    base = f"/api/v1/workspaces/{ws}"
    pull = ok(
        await owner.post(
            f"{base}/destinations",
            json={"name": "A", "slug": "dest-a", "type": "pull", "config": {}},
        )
    )
    ok(
        await owner.post(
            f"{base}/destinations",
            json={
                "name": "B",
                "slug": "brevo-b",
                "type": "brevo",
                "config": {"api_base": "https://brevo.invalid"},
                "credentials": {"api_key": "dummy-brevo-key"},
                "attribute_mapping": {"first_name": "FIRSTNAME"},
            },
        )
    )

    async def token(**scope: Any) -> str:
        body = {"kind": "agent", "name": "t", "purposes": ["marketing"], **scope}
        return str(ok(await owner.post(f"{base}/tokens", json=body))["token"])

    scoped = await token(destination_ids=[pull["id"]])
    unscoped = await token()
    service = await token(kind="service", destination_id=pull["id"], purposes=None)

    calls: list[tuple[str, str]] = []
    failing = {"on": False}

    def list_attributes(api_base: str, api_key: str) -> set[str]:
        calls.append((api_base, api_key))
        if failing["on"]:
            raise DestinationError('Brevo attributes lookup failed (401): {"message":"dummy"}')
        return {"FIRSTNAME"}

    monkeypatch.setattr(brevo, "list_attributes", list_attributes)

    query = {"source_id": "demo-club", "purpose": "marketing", "query": QUERY}
    unsealed = ok(await owner.post(f"{base}/snapshots", json=query), 202)
    deliver = {"snapshot_id": unsealed["id"], "destination": "brevo-b", "list_name": "x"}

    # A token scoped to another destination, over MCP.
    refused = await mcp_call(world, scoped, "deliver_snapshot", deliver)
    assert "destination_not_allowed" in refused["error"]
    # A service token bound to another destination, over REST.
    async with world.agent(service) as client:
        assert (await client.post(f"{base}/deliveries", json=deliver)).status_code == 403
    assert calls == []

    # A disabled destination, with a sealed snapshot and a token that may deliver there.
    sealed = await _wait_sealed(owner, world, ws, unsealed["id"])
    deliver["snapshot_id"] = sealed["id"]
    ok(await owner.patch(f"{base}/destinations/brevo-b", json={"enabled": False}))
    disabled = await mcp_call(world, unscoped, "deliver_snapshot", deliver)
    assert "destination_disabled" in disabled["error"]
    assert calls == []

    # Authorized: the account is checked, once. A failure tells the token only its code.
    ok(await owner.patch(f"{base}/destinations/brevo-b", json={"enabled": True}))
    failing["on"] = True
    failed = await mcp_call(world, unscoped, "deliver_snapshot", deliver)
    assert "destination_error" in failed["error"] and "dummy" not in failed["error"]
    assert calls == [("https://brevo.invalid", "dummy-brevo-key")]
    async with world.agent(unscoped) as client:
        rest = err(await client.post(f"{base}/deliveries", json=deliver), 502, "destination_error")
    assert "dummy" not in rest["message"]
    # A logged-in member who asks sees the provider's answer.
    assert (
        "dummy"
        in err(await owner.post(f"{base}/deliveries", json=deliver), 502, "destination_error")[
            "message"
        ]
    )

    failing["on"] = False
    delivery = await mcp_call(world, unscoped, "deliver_snapshot", deliver)
    assert delivery["status"] in ("pending_approval", "rendering"), delivery
