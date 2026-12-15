"""Replay a sealed snapshot's rows: to derive a child without some keys (erasure) and to render
it for a destination. Hashes are checked on the way in, so tampered data is never derived from."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from padhoc.keys import KeyType, normalize_key
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.errors import ValidationFailed
from padhoc_core.storage import Storage


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rows_from_parquet(
    storage: Storage,
    prefix: str,
    files: Iterable[dict[str, Any]],
    columns: list[dict[str, Any]],
    *,
    executed_at: datetime,
    chunk_rows: int = 50_000,
) -> Iterator[StreamHeader | list[tuple[Any, ...]]]:
    """Replay a sealed snapshot's rows from storage (used to derive child snapshots)."""
    infos = [
        ColumnInfo(name=c["name"], db_type=c.get("db_type", "unknown"), arrow_type=c["type"])
        for c in columns
    ]
    yield StreamHeader(executed_at=executed_at, columns=infos)
    names = [c.name for c in infos]
    with tempfile.TemporaryDirectory(prefix="padhoc-derive-") as tmp_name:
        tmp = Path(tmp_name)
        for entry in files:
            local = tmp / Path(entry["path"]).name
            storage.download_to(prefix + entry["path"], local)
            if _sha256_file(local) != entry["sha256"]:
                raise ValidationFailed(
                    f"hash mismatch while reading {entry['path']}; refusing to derive from tampered data"
                )
            parquet = pq.ParquetFile(str(local))
            for batch in parquet.iter_batches(batch_size=chunk_rows, columns=names):
                records = batch.to_pylist()
                yield [tuple(record[name] for name in names) for record in records]


def filter_rows(
    rows: Iterator[StreamHeader | list[tuple[Any, ...]]],
    *,
    key_index: int,
    keyring: WorkspaceKeyring,
    key_type: str,
    default_country: str | None,
    remove: set[bytes],
) -> Iterator[StreamHeader | list[tuple[Any, ...]]]:
    """Drop rows whose key HMAC is in ``remove``. Keys in a sealed snapshot are already normalized."""
    for item in rows:
        if isinstance(item, StreamHeader):
            yield item
            continue
        kept: list[tuple[Any, ...]] = []
        for row in item:
            normalized = normalize_key(
                row[key_index], KeyType(key_type), default_country=default_country
            )
            if (
                normalized.valid
                and normalized.value is not None
                and keyring.membership_hmac(normalized.value) in remove
            ):
                continue
            kept.append(row)
        if kept:
            yield kept
