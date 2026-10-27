"""Adapter interface.

An adapter has four jobs: describe its fields, check a request, stream rows and say which
query language it speaks. The manifest records the adapter type, query language and version.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from sealpod_core.catalog.schema import Catalog


@dataclass(frozen=True, slots=True)
class ColumnInfo:
    name: str
    db_type: str
    arrow_type: str


@dataclass(slots=True)
class StreamHeader:
    executed_at: datetime
    columns: list[ColumnInfo]


class SourceAdapter(Protocol):
    type: str
    query_language: str
    adapter_version: str

    def test(self) -> dict[str, Any]: ...
    def introspect(self, schema: str) -> Catalog: ...
    def count(self, sql: str) -> int: ...
    def sample(self, sql: str, limit: int) -> tuple[list[ColumnInfo], list[tuple[Any, ...]]]: ...
    def stream(
        self, sql: str, chunk_rows: int
    ) -> Iterator[StreamHeader | list[tuple[Any, ...]]]: ...
