"""Convert sealed Parquet parts into the formats destinations ask for."""

from __future__ import annotations

import csv
import hashlib
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from padhoc_core.errors import ValidationFailed
from padhoc_core.storage import Storage


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_parts(
    storage: Storage, prefix: str, files: list[dict[str, Any]], into: Path
) -> list[Path]:
    """Download every data part and verify its hash before anything is converted or pushed."""
    paths: list[Path] = []
    for entry in files:
        local = into / Path(entry["path"]).name
        storage.download_to(prefix + entry["path"], local)
        if _sha256_file(local) != entry["sha256"]:
            raise ValidationFailed(
                f"hash mismatch for {entry['path']}; refusing to deliver tampered data"
            )
        paths.append(local)
    return paths


def iter_records(
    paths: list[Path], columns: list[str], batch_size: int = 50_000
) -> Iterator[list[dict[str, Any]]]:
    for path in paths:
        parquet = pq.ParquetFile(str(path))
        for batch in parquet.iter_batches(batch_size=batch_size, columns=columns):
            yield batch.to_pylist()


def write_csv(paths: list[Path], *, columns: list[str], header: list[str], out: Path) -> int:
    """Write selected columns to ``out`` with ``header`` as column names. Returns the row count."""
    rows = 0
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        for batch in iter_records(paths, columns):
            for record in batch:
                writer.writerow(
                    [
                        "" if record.get(name) is None else text_value(record[name])
                        for name in columns
                    ]
                )
                rows += 1
    return rows


def text_value(value: Any) -> str:
    """How a Parquet value is written into a CSV cell."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


class TempDir:
    def __init__(self, prefix: str = "padhoc-deliver-") -> None:
        self._dir = tempfile.TemporaryDirectory(prefix=prefix)
        self.path = Path(self._dir.name)

    def __enter__(self) -> Path:
        return self.path

    def __exit__(self, *exc: object) -> None:
        self._dir.cleanup()


def safe_name(value: str, fallback: str = "snapshot") -> str:
    """A list name reduced to characters that are safe in object keys and file names."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip()).strip("-.")[:60]
    return cleaned or fallback
