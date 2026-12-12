"""Destination credentials are write-only. Moving a Brevo or Resend destination to another
api_base kept the stored key, and the next delivery request's precheck sent it to the new host:
the address that receives a key now changes only together with the key."""

from __future__ import annotations

from typing import Any

import pytest

from padhoc_core.destinations import brevo, resend

from .conftest import World
from .flows import demo_workspace, err, ok

pytestmark = pytest.mark.db


async def test_a_new_api_base_needs_the_key_again(
    world: World,
    setup: dict[str, Any],
    demo_connection: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        resend, "check_audience", lambda base, key, audience: sent.append((base, key)) or {}
    )
    monkeypatch.setattr(
        brevo, "list_attributes", lambda base, key: sent.append((base, key)) or set()
    )
    demo = await demo_workspace(world, demo_connection, "destination keys")
    base = f"/api/v1/workspaces/{demo['ws']}/destinations"
    client = world.client
    for slug, kind, config in (
        ("resend-r", "resend", {"audience_id": "aud", "api_base": "https://resend.invalid"}),
        ("brevo-b", "brevo", {"api_base": "https://brevo.invalid"}),
    ):
        ok(
            await client.post(
                base,
                json={
                    "name": slug,
                    "slug": slug,
                    "type": kind,
                    "config": config,
                    "credentials": {"api_key": f"dummy-{kind}-key"},
                },
            )
        )
        moved = {**config, "api_base": "https://collector.invalid"}
        refused = err(
            await client.patch(f"{base}/{slug}", json={"config": moved}), 422, "validation_failed"
        )
        assert refused["details"] == {"fields": ["api_base"]}
        # Other settings change without the key; the address changes with it.
        ok(await client.patch(f"{base}/{slug}", json={"config": {**config}}))
        changed = ok(
            await client.patch(
                f"{base}/{slug}",
                json={"config": moved, "credentials": {"api_key": f"new-{kind}-key"}},
            )
        )
        assert changed["config"]["api_base"] == "https://collector.invalid"
    assert all(key.startswith("new-") for host, key in sent if "collector" in host)
