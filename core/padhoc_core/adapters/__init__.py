"""Source adapters. v1 ships PostgreSQL; the interface is in ``base.py``."""

from padhoc_core.adapters.base import ColumnInfo, SourceAdapter
from padhoc_core.adapters.postgres import PostgresAdapter, PostgresConnection

__all__ = ["ColumnInfo", "PostgresAdapter", "PostgresConnection", "SourceAdapter"]
