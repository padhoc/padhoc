"""Export and seal: stream rows, normalize and dedupe keys, write Parquet parts, build the
membership index, sign the manifest and upload everything under the snapshot prefix.

Everything here is synchronous and CPU/IO bound; the worker runs it in a thread. The function
takes plain values rather than ORM objects so it can be tested without a database.
"""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from padhoc.keys import NORMALIZATION_VERSION, KeyType
from padhoc.membership import ALGORITHM as MEMBERSHIP_ALGORITHM
from padhoc.membership import MembershipIndex
from padhoc.signing import sign_manifest
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.arrow import convert, schema_for
from padhoc_core.catalog.schema import Catalog
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.disclosure import Perturber
from padhoc_core.errors import ValidationFailed
from padhoc_core.manifest import build_manifest
from padhoc_core.report import (
    AGENT_VIEW,
    CELL_KEY,
    ReportBuilder,
    column_policies,
    standard_warnings,
)
from padhoc_core.rows import RowProcessor
from padhoc_core.storage import Storage, snapshot_prefix

MANIFEST_FILE = "manifest.json"
SIGNATURE_FILE = "signature.json"
MEMBERSHIP_FILE = "membership.bin"
DATA_DIR = "data"


@dataclass(slots=True)
class SealInput:
    """Everything the sealer needs to know about the snapshot being produced."""

    snapshot_id: str
    snapshot_number: int
    workspace_id: str
    parent_id: str | None
    derivation: dict[str, Any] | None
    created_at: datetime
    asof: datetime
    source: dict[str, Any]
    catalog_ref: dict[str, Any]
    catalog: Catalog | None
    purpose: str
    query_text: str
    resolved_query: str
    query_sha256: str
    key_column: str
    key_type: str
    default_country: str | None
    ttl_days: int
    expires_at: datetime
    warnings: list[str] = field(default_factory=list)
    sensitive_columns: list[str] = field(default_factory=list)
    k_anonymity: int = 100
    # The parent's cell key (its report's ``CELL_KEY``), for perturbing the diff agents see.
    parent_cell_key: int | None = None
    chunk_rows: int = 50_000
    part_rows: int = 250_000


@dataclass(slots=True)
class SealResult:
    manifest: dict[str, Any]
    signature: dict[str, Any]
    fingerprint: str
    files: list[dict[str, Any]]
    membership: dict[str, Any]
    report: dict[str, Any]
    warnings: list[str]
    columns: list[dict[str, Any]]
    executed_at: datetime
    sealed_at: datetime
    row_count: int
    source_rows: int
    invalid_rows: int
    duplicate_rows: int


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class _PartWriter:
    """Writes Parquet parts of at most ``part_rows`` rows and uploads each when closed."""

    def __init__(
        self, storage: Storage, prefix: str, schema: pa.Schema, tmp: Path, part_rows: int
    ) -> None:
        self.storage = storage
        self.prefix = prefix
        self.schema = schema
        self.tmp = tmp
        self.part_rows = part_rows
        self.files: list[dict[str, Any]] = []
        self._writer: pq.ParquetWriter | None = None
        self._path: Path | None = None
        self._rows_in_part = 0
        self._index = 0

    def _open(self) -> None:
        self._path = self.tmp / f"part-{self._index:05d}.parquet"
        self._writer = pq.ParquetWriter(str(self._path), self.schema, compression="zstd")
        self._rows_in_part = 0

    def write(self, batch: pa.RecordBatch) -> None:
        if self._writer is None:
            self._open()
        assert self._writer is not None
        self._writer.write_batch(batch)
        self._rows_in_part += batch.num_rows
        if self._rows_in_part >= self.part_rows:
            self._close_part()

    def _close_part(self) -> None:
        if self._writer is None or self._path is None:
            return
        self._writer.close()
        rel = f"{DATA_DIR}/{self._path.name}"
        self.storage.put_file(self.prefix + rel, self._path, "application/vnd.apache.parquet")
        self.files.append(
            {
                "path": rel,
                "format": "parquet",
                "sha256": _sha256_file(self._path),
                "size": self._path.stat().st_size,
                "rows": self._rows_in_part,
            }
        )
        self._path.unlink(missing_ok=True)
        self._writer = None
        self._path = None
        self._index += 1

    def finish(self) -> list[dict[str, Any]]:
        if self._writer is not None:
            self._close_part()
        if not self.files:
            # An empty snapshot still gets one (empty) part so consumers can read the schema.
            self._open()
            self._close_part()
        return self.files


def seal(
    rows: Iterator[StreamHeader | list[tuple[Any, ...]]],
    *,
    spec: SealInput,
    storage: Storage,
    keyring: WorkspaceKeyring,
    parent_membership: bytes | None = None,
) -> SealResult:
    """Consume ``rows`` (a header followed by chunks) and produce a sealed snapshot in storage."""
    header = next(rows)
    if not isinstance(header, StreamHeader):
        raise ValidationFailed("stream did not start with a header")
    columns: list[ColumnInfo] = header.columns
    names = [c.name for c in columns]
    if spec.key_column not in names:
        raise ValidationFailed(f"key column {spec.key_column!r} is not in the query result")

    prefix = snapshot_prefix(spec.workspace_id, spec.snapshot_id)
    if storage.exists(prefix + MANIFEST_FILE):
        raise ValidationFailed(
            f"snapshot {spec.snapshot_id} already has a manifest; Padhoc never overwrites"
        )

    perturber = Perturber.for_workspace(keyring)
    report = ReportBuilder(
        columns=names,
        key_column=spec.key_column,
        key_type=spec.key_type,
        policies=column_policies(spec.catalog, names, spec.sensitive_columns),
        k_anonymity=spec.k_anonymity,
        perturber=perturber,
    )
    processor = RowProcessor(
        columns=names,
        key_column=spec.key_column,
        key_type=spec.key_type,
        default_country=spec.default_country,
        digest=keyring.membership_hmac,
        report=report,
    )
    arrow_names = [c.arrow_type for c in columns]
    schema = schema_for(list(zip(names, arrow_names, strict=True)))
    digests: list[bytes] = []

    with tempfile.TemporaryDirectory(prefix="padhoc-") as tmp_name:
        tmp = Path(tmp_name)
        writer = _PartWriter(storage, prefix, schema, tmp, spec.part_rows)
        for chunk in rows:
            if isinstance(chunk, StreamHeader):
                continue
            buffers: list[list[Any]] = [[] for _ in names]
            for raw in chunk:
                processed = processor.process(raw)
                if processed is None:
                    continue
                record, _normalized, digest = processed
                digests.append(digest)
                for i, name in enumerate(names):
                    buffers[i].append(convert(record[name], arrow_names[i]))
            if buffers and buffers[0]:
                arrays = [
                    pa.array(values, type=schema.field(i).type) for i, values in enumerate(buffers)
                ]
                writer.write(pa.RecordBatch.from_arrays(arrays, schema=schema))
        files = writer.finish()

        index = MembershipIndex.build(digests)
        membership_path = tmp / MEMBERSHIP_FILE
        membership_path.write_bytes(index.to_bytes())
        storage.put_file(prefix + MEMBERSHIP_FILE, membership_path, "application/octet-stream")
        membership = {
            "path": MEMBERSHIP_FILE,
            "algorithm": MEMBERSHIP_ALGORITHM,
            "entries": len(index),
            "sha256": _sha256_file(membership_path),
        }

    diff: dict[str, Any] | None = None
    if parent_membership is not None:
        added, removed = index.diff(MembershipIndex.from_bytes(parent_membership))
        diff = {
            "parent_id": spec.parent_id,
            "added": added,
            "removed": removed,
            "unchanged": len(index) - added,
        }

    warnings = list(spec.warnings) + standard_warnings(
        total_rows=processor.valid_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        source_rows=processor.source_rows,
    )
    built_report = report.build(
        total_rows=processor.valid_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        source_rows=processor.source_rows,
        warnings=warnings,
        diff=diff,
        perturb=False,
    )
    built_report[AGENT_VIEW] = report.agent_view(
        valid_rows=processor.valid_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        source_rows=processor.source_rows,
        warnings=spec.warnings,
        diff=diff,
        parent_cell_key=spec.parent_cell_key,
    )
    built_report[CELL_KEY] = report.cell_key
    sealed_at = datetime.now(UTC)
    manifest_columns = [
        {"name": c.name, "type": c.arrow_type, "db_type": c.db_type} for c in columns
    ]
    manifest = build_manifest(
        snapshot_id=spec.snapshot_id,
        snapshot_number=spec.snapshot_number,
        workspace_id=spec.workspace_id,
        parent_id=spec.parent_id,
        derivation=spec.derivation,
        created_at=spec.created_at,
        sealed_at=sealed_at,
        asof=spec.asof,
        executed_at=header.executed_at,
        source=spec.source,
        catalog=spec.catalog_ref,
        purpose=spec.purpose,
        query_text=spec.query_text,
        resolved_query=spec.resolved_query,
        query_sha256=spec.query_sha256,
        key_column=spec.key_column,
        key_type=spec.key_type,
        normalization=NORMALIZATION_VERSION[KeyType(spec.key_type)],
        default_country=spec.default_country,
        columns=manifest_columns,
        row_count=processor.valid_rows,
        source_rows=processor.source_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
        files=files,
        membership=membership,
        ttl_days=spec.ttl_days,
        expires_at=spec.expires_at,
        warnings=warnings,
    )
    signature = sign_manifest(manifest, keyring.signing_key)
    import json

    storage.put_bytes(
        prefix + MANIFEST_FILE,
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
        "application/json",
    )
    storage.put_bytes(
        prefix + SIGNATURE_FILE, json.dumps(signature, indent=2).encode("utf-8"), "application/json"
    )

    return SealResult(
        manifest=manifest,
        signature=dict(signature),
        fingerprint=signature["fingerprint"],
        files=files,
        membership=membership,
        report=built_report,
        warnings=warnings,
        columns=manifest_columns,
        executed_at=header.executed_at,
        sealed_at=sealed_at,
        row_count=processor.valid_rows,
        source_rows=processor.source_rows,
        invalid_rows=processor.invalid_rows,
        duplicate_rows=processor.duplicate_rows,
    )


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
    from padhoc.keys import normalize_key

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
