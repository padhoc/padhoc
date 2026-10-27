"""Resend audiences: contacts are created one by one (Resend has no bulk import endpoint),
with retries on rate limits. Fine for thousands of rows; for larger lists use a destination
that imports files."""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

import httpx

from sealpod_core.errors import DestinationError

TIMEOUT = 30.0
MAX_RETRIES = 6


def _client(api_base: str, api_key: str) -> httpx.Client:
    return httpx.Client(
        base_url=api_base.rstrip("/"),
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=TIMEOUT,
    )


def check_audience(api_base: str, api_key: str, audience_id: str) -> dict[str, Any]:
    with _client(api_base, api_key) as client:
        response = client.get(f"/audiences/{audience_id}")
        if response.status_code >= 400:
            raise DestinationError(
                f"Resend audience {audience_id} not reachable ({response.status_code})",
                code="resend_audience_missing",
            )
        return {"audience": response.json().get("name"), "ok": True}


def push_contacts(
    api_base: str, api_key: str, audience_id: str, contacts: Iterable[dict[str, Any]]
) -> dict[str, int]:
    created = failed = 0
    with _client(api_base, api_key) as client:
        for contact in contacts:
            payload = {"email": contact["email"], "unsubscribed": False}
            if contact.get("first_name"):
                payload["first_name"] = str(contact["first_name"])[:100]
            if contact.get("last_name"):
                payload["last_name"] = str(contact["last_name"])[:100]
            if _post_with_retry(client, f"/audiences/{audience_id}/contacts", payload):
                created += 1
            else:
                failed += 1
    return {"created": created, "failed": failed}


def _post_with_retry(client: httpx.Client, path: str, payload: dict[str, Any]) -> bool:
    delay = 0.5
    for _attempt in range(MAX_RETRIES):
        response = client.post(path, json=payload)
        if response.status_code < 400:
            return True
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(delay)
            delay = min(delay * 2, 10)
            continue
        if response.status_code == 422:
            return False
        raise DestinationError(
            f"Resend request failed ({response.status_code}): {response.text[:200]}"
        )
    raise DestinationError(
        "Resend kept rate-limiting; delivery aborted", code="resend_rate_limited"
    )
