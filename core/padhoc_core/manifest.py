"""Build manifests (spec/manifest.md). Integers and strings only; never floats."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from padhoc.manifest import MANIFEST_VERSION


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def build_manifest(
    *,
    snapshot_id: str,
    snapshot_number: int,
    workspace_id: str,
    parent_id: str | None,
    derivation: dict[str, Any] | None,
    created_at: datetime,
    sealed_at: datetime,
    asof: datetime,
    executed_at: datetime,
    source: dict[str, Any],
    catalog: dict[str, Any],
    purpose: str,
    query_text: str,
    resolved_query: str,
    query_sha256: str,
    key_column: str,
    key_type: str,
    normalization: str,
    default_country: str | None,
    columns: list[dict[str, Any]],
    row_count: int,
    source_rows: int,
    invalid_rows: int,
    duplicate_rows: int,
    files: list[dict[str, Any]],
    membership: dict[str, Any],
    ttl_days: int,
    expires_at: datetime,
    warnings: list[str],
    grain: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """``grain`` describes a file of rows (ADR 0016, spec 1.1): one row per row of a dataset,
    deduplicated on its row column, with the columns that leave. A list has none."""
    manifest: dict[str, Any] = {
        "padhoc_manifest_version": MANIFEST_VERSION,
        "snapshot_id": snapshot_id,
        "snapshot_number": snapshot_number,
        "workspace_id": workspace_id,
        "parent_id": parent_id,
        "derivation": derivation,
        "created_at": iso(created_at),
        "sealed_at": iso(sealed_at),
        "asof": iso(asof),
        "executed_at": iso(executed_at),
        "source": source,
        "catalog": catalog,
        "purpose": purpose,
        "query": {
            "language": "sql",
            "text": query_text,
            "resolved": resolved_query,
            "sha256": query_sha256,
            "parameters": {"asof": iso(asof)},
        },
        "key": {
            "column": key_column,
            "type": key_type,
            "normalization": normalization,
            "default_country": default_country,
        },
        "dedupe": {"rule": "first-row-wins", "on": "normalized_key"},
        "schema": {"columns": columns},
        "rows": {
            "count": row_count,
            "source_rows": source_rows,
            "invalid": invalid_rows,
            "duplicates": duplicate_rows,
        },
        "files": files,
        "membership_index": membership,
        "retention": {"ttl_days": ttl_days, "expires_at": iso(expires_at)},
        "warnings": list(warnings),
    }
    if grain is not None:
        manifest["grain"] = grain
        manifest["dedupe"] = {"rule": "first-row-wins", "on": "row_column"}
    return manifest
