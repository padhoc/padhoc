"""Slack incoming webhooks and generic signed webhooks. Payloads never contain personal data:
only numbers, counts, purpose, destination and a link behind the login."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any

import httpx

SIGNATURE_HEADER = "X-Padhoc-Signature"
TIMEOUT = 15.0


def slack_escape(value: str) -> str:
    """Slack reads ``<...>`` as a link or a mention (``<!channel>``) and ``&`` as an entity.
    Titles and bodies carry names an agent chose (a destination, a list, a proposal), so they are
    escaped to show as typed; only Padhoc's own link below is markup."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


async def post_slack(webhook_url: str, *, title: str, body: str, link: str | None) -> None:
    text = f"*{slack_escape(title)}*\n{slack_escape(body)}"
    if link:
        text += f"\n<{link}|Open in Padhoc>"
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.post(webhook_url, json={"text": text})
        response.raise_for_status()


def sign_payload(secret: str, timestamp: int, payload: bytes) -> str:
    mac = hmac.new(
        secret.encode("utf-8"), f"{timestamp}.".encode() + payload, hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={mac}"


def verify_signature(
    secret: str, header: str, payload: bytes, *, tolerance_seconds: int = 300
) -> bool:
    """Reference verifier for webhook consumers (also used in tests)."""
    try:
        parts = dict(part.split("=", 1) for part in header.split(","))
        timestamp = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - timestamp) > tolerance_seconds:
        return False
    expected = sign_payload(secret, timestamp, payload)
    return hmac.compare_digest(expected, header)


async def post_webhook(url: str, secret: str | None, event: dict[str, Any]) -> None:
    payload = json.dumps(event, separators=(",", ":"), sort_keys=True).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "padhoc-webhook/1"}
    if secret:
        headers[SIGNATURE_HEADER] = sign_payload(secret, int(time.time()), payload)
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.post(url, content=payload, headers=headers)
        response.raise_for_status()
