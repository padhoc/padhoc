"""Row processing shared by previews and exports: key normalization, validation, dedupe."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from padhoc.keys import KeyType, normalize_key
from padhoc_core.report import ReportBuilder


@dataclass(slots=True)
class RowProcessor:
    """Feed raw rows in; get rows with a normalized key out, or ``None`` when dropped."""

    columns: list[str]
    key_column: str
    key_type: str
    default_country: str | None
    digest: Callable[[str], bytes]
    report: ReportBuilder
    source_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    _seen: set[bytes] = field(default_factory=set)
    _key_index: int = -1

    def __post_init__(self) -> None:
        try:
            self._key_index = self.columns.index(self.key_column)
        except ValueError as exc:
            raise ValueError(f"key column {self.key_column!r} is not in the result") from exc

    def process(self, row: tuple[Any, ...]) -> tuple[dict[str, Any], str, bytes] | None:
        self.source_rows += 1
        normalized = normalize_key(
            row[self._key_index], KeyType(self.key_type), default_country=self.default_country
        )
        if not normalized.valid or normalized.value is None:
            self.invalid_rows += 1
            self.report.note_invalid(normalized.reason or "invalid", row[self._key_index])
            return None
        digest = self.digest(normalized.value)
        raw_key = row[self._key_index]
        if digest in self._seen:
            self.duplicate_rows += 1
            self.report.note_duplicate(raw_key)
            return None
        self._seen.add(digest)
        self.valid_rows += 1
        record = dict(zip(self.columns, row, strict=True))
        record[self.key_column] = normalized.value
        self.report.observe(record, normalized.value, raw_key)
        return record, normalized.value, digest


def sha256_digest(normalized_key: str) -> bytes:
    """Digest used for previews, where no workspace HMAC is needed (nothing is stored)."""
    return hashlib.sha256(normalized_key.encode("utf-8")).digest()
