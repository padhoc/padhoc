"""Canonical JSON and fingerprints (spec/manifest.md, section "Canonical form").

The canonical form is deliberately small: UTF-8, keys sorted bytewise, no whitespace,
no floats. Floats are rejected because their textual form is not stable across
languages; a manifest only ever contains integers, strings, booleans, null, lists and
objects.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

FINGERPRINT_PREFIX = "sha256:"


def _reject_floats(value: Any) -> None:
    if isinstance(value, float):
        raise ValueError("manifests must not contain floats; use integers or strings")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("manifest keys must be strings")
            _reject_floats(item)
    elif isinstance(value, list | tuple):
        for item in value:
            _reject_floats(item)


def canonical_json(value: Any) -> bytes:
    """Serialize ``value`` to its canonical byte form."""
    _reject_floats(value)
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def fingerprint(manifest: Any) -> str:
    """Return ``sha256:<hex>`` of the canonical manifest bytes."""
    digest = hashlib.sha256(canonical_json(manifest)).hexdigest()
    return f"{FINGERPRINT_PREFIX}{digest}"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
