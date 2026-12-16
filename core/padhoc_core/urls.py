"""URLs in text that Padhoc stores or shows: tokens never get one (AGENTS.md), and a presigned
URL is not kept once it was handed over. The exception is ``review_url`` on a delivery that waits
for approval, which Padhoc makes itself: a page behind the login, not a file (ADR 0017).

A platform's answer can echo the file URL Padhoc gave it (a Brevo import payload, an error
body), and an error text can name an endpoint. ``withhold_urls`` is for what a token reads;
``drop_presigned`` is for what Padhoc stores: a presigned URL is a short-lived credential that
nobody needs after the transfer, while other URLs stay for people.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

WITHHELD = "[url withheld]"
DROPPED = "[presigned url removed]"

# Any scheme (http, https, s3, memory, postgresql…) up to the next whitespace or quote.
_URL = re.compile(r"""\b[a-z][a-z0-9+.-]*://[^\s"'<>]*""", re.IGNORECASE)
# The query of a presigned URL (S3 v2 and v4, Google, Azure SAS), with or without its scheme.
_SIGNED = (
    r"[?&](?:x-amz-signature|x-amz-credential|x-goog-signature|x-goog-credential"
    r"|awsaccesskeyid|signature|sig)="
)
_PRESIGNED_QUERY = re.compile(r"""[^\s"'<>]*""" + _SIGNED + r"""[^\s"'<>]*""", re.IGNORECASE)
_SIGNED_RE = re.compile(_SIGNED, re.IGNORECASE)


def withhold_urls(value: Any) -> Any:
    """Every URL in every string, however deeply nested, replaced for a token."""
    return _walk(value, _withhold)


def drop_presigned(value: Any) -> Any:
    """Presigned URLs replaced before Padhoc stores a platform's answer or an error."""
    return _walk(value, _drop)


def _withhold(text: str) -> str:
    return _URL.sub(WITHHELD, _PRESIGNED_QUERY.sub(WITHHELD, text))


def _drop(text: str) -> str:
    text = _URL.sub(lambda m: DROPPED if _SIGNED_RE.search(m.group(0)) else m.group(0), text)
    return _PRESIGNED_QUERY.sub(DROPPED, text)


def _walk(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {key: _walk(item, change) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_walk(item, change) for item in value]
    return value
