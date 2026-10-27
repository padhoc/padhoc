"""Key column normalization and validation (spec/keys.md).

Three key types exist in v1. The rules are part of the spec because the membership
index is computed over the *normalized* key: a consumer who wants to ask "was this
address in snapshot 123?" has to normalize exactly like the server did.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class KeyType(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    ID = "id"


NORMALIZATION_VERSION = {
    KeyType.EMAIL: "email-v1",
    KeyType.PHONE: "phone-e164-v1",
    KeyType.ID: "id-v1",
}

# Deliberately permissive: one "@", a non-empty local part, a domain that contains a dot and
# no whitespace anywhere. Stricter RFC parsing rejects real addresses and helps nobody here;
# the destination (an ESP) validates deliverability.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$")


@dataclass(frozen=True, slots=True)
class NormalizedKey:
    value: str | None
    valid: bool
    reason: str | None = None


def normalize_email(raw: Any) -> NormalizedKey:
    if raw is None:
        return NormalizedKey(None, False, "null")
    text = str(raw).strip().lower()
    if not text:
        return NormalizedKey(None, False, "empty")
    if ".." in text.split("@")[-1] or not _EMAIL_RE.match(text):
        return NormalizedKey(text, False, "syntax")
    return NormalizedKey(text, True)


def normalize_phone(raw: Any, default_country: str | None) -> NormalizedKey:
    if raw is None:
        return NormalizedKey(None, False, "null")
    text = str(raw).strip()
    if not text:
        return NormalizedKey(None, False, "empty")
    try:
        import phonenumbers
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError(
            "phone keys need the 'phonenumbers' package: pip install 'sealpod[phone]'"
        ) from exc
    try:
        parsed = phonenumbers.parse(text, default_country)
    except phonenumbers.NumberParseException:
        return NormalizedKey(text, False, "unparseable")
    if not phonenumbers.is_valid_number(parsed):
        return NormalizedKey(text, False, "invalid")
    return NormalizedKey(
        phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164), True
    )


def normalize_id(raw: Any) -> NormalizedKey:
    if raw is None:
        return NormalizedKey(None, False, "null")
    text = raw if isinstance(raw, str) else str(raw)
    if not text.strip():
        return NormalizedKey(None, False, "empty")
    return NormalizedKey(text, True)


def normalize_key(
    raw: Any, key_type: KeyType | str, *, default_country: str | None = None
) -> NormalizedKey:
    """Normalize and validate one key value according to its type."""
    kind = KeyType(key_type)
    if kind is KeyType.EMAIL:
        return normalize_email(raw)
    if kind is KeyType.PHONE:
        return normalize_phone(raw, default_country)
    return normalize_id(raw)


def mask_key(value: str | None, key_type: KeyType | str) -> str:
    """Mask a key for reports: ``j***@gmail.com``, ``+3161*****89``, ``ab***``."""
    if value is None:
        return "∅"
    kind = KeyType(key_type)
    if kind is KeyType.EMAIL and "@" in value:
        local, domain = value.rsplit("@", 1)
        return f"{local[:1]}***@{domain}"
    if kind is KeyType.PHONE:
        if len(value) <= 6:
            return "*" * len(value)
        return f"{value[:5]}{'*' * (len(value) - 7)}{value[-2:]}"
    return f"{value[:2]}***" if len(value) > 2 else "***"


def mask_value(value: Any) -> str:
    """Mask a non-key PII value: first character plus stars, length hidden."""
    if value is None:
        return "∅"
    text = str(value)
    return f"{text[:1]}***" if text else ""
