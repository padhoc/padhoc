"""Source adapters. v1 ships PostgreSQL; the interface is in ``base.py``."""

from sealpod_core.adapters.base import ColumnInfo, SourceAdapter
from sealpod_core.adapters.postgres import PostgresAdapter, PostgresConnection

__all__ = ["ColumnInfo", "PostgresAdapter", "PostgresConnection", "SourceAdapter"]
