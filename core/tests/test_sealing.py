"""The sealing pipeline end to end, without a database: rows in, verified snapshot out."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sealpod import MembershipIndex, VerificationError, verify_signature, verify_snapshot_dir
from sealpod_core.adapters.base import ColumnInfo, StreamHeader
from sealpod_core.catalog.schema import Catalog
from sealpod_core.crypto import WorkspaceKeyring
from sealpod_core.errors import ValidationFailed
from sealpod_core.sealing import SealInput, filter_rows, rows_from_parquet, seal
from sealpod_core.storage import MemoryStorage, snapshot_prefix

WS = "00000000-0000-4000-8000-000000000001"
COLUMNS = [
    ColumnInfo("email", "text", "string"),
    ColumnInfo("first_name", "text", "string"),
    ColumnInfo("country", "text", "string"),
    ColumnInfo("fan_id", "int8", "int64"),
]


def _spec(
    snapshot_id: str,
    *,
    parent_id: str | None = None,
    catalog: Catalog | None = None,
    derivation: dict | None = None,
) -> SealInput:
    now = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
    return SealInput(
        snapshot_id=snapshot_id,
        snapshot_number=1,
        workspace_id=WS,
        parent_id=parent_id,
        derivation=derivation,
        created_at=now,
        asof=now,
        source={
            "id": "src",
            "slug": "demo",
            "type": "postgres",
            "query_language": "sql",
            "adapter_version": "1",
        },
        catalog_ref={"template": "t", "version": 1},
        catalog=catalog,
        purpose="marketing",
        query_text="SELECT email, first_name, country, fan_id FROM marketing_contacts",
        resolved_query="SELECT email, first_name, country, fan_id FROM sealpod.marketing_contacts",
        query_sha256="0" * 64,
        key_column="email",
        key_type="email",
        default_country=None,
        ttl_days=7,
        expires_at=now + timedelta(days=7),
        k_anonymity=2,
        chunk_rows=2,
        part_rows=3,
    )


def _rows(n: int = 7):
    yield StreamHeader(executed_at=datetime(2026, 10, 27, 12, 0, 1, tzinfo=UTC), columns=COLUMNS)
    rows = [(f"User{i}@Example.org", f"Name{i}", "NL" if i % 2 else "BE", i) for i in range(n)]
    rows.append(("user1@example.org", "Dup", "NL", 99))  # duplicate of row 1
    rows.append(("broken", "Bad", "NL", 100))  # invalid key
    for i in range(0, len(rows), 2):
        yield rows[i : i + 2]


def _dump(storage: MemoryStorage, snapshot_id: str, into: Path) -> Path:
    prefix = snapshot_prefix(WS, snapshot_id)
    for key in storage.list_keys(prefix):
        target = into / key[len(prefix) :]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(storage.get_bytes(key))
    return into


def test_seal_produces_verifiable_snapshot(
    keyring: WorkspaceKeyring, catalog: Catalog, tmp_path: Path
) -> None:
    storage = MemoryStorage()
    result = seal(_rows(), spec=_spec("snap-1", catalog=catalog), storage=storage, keyring=keyring)
    assert (result.row_count, result.source_rows, result.invalid_rows, result.duplicate_rows) == (
        7,
        9,
        1,
        1,
    )
    assert sum(f["rows"] for f in result.files) == 7 and len(result.files) == 2, (
        "parts roll over around part_rows"
    )
    assert result.membership["entries"] == 7
    assert result.manifest["key"]["normalization"] == "email-v1"
    assert result.report["examples"][0]["email"] == "u***@example.org"
    assert result.report["examples"][0]["first_name"] == "N***"
    assert result.signature["fingerprint"] == result.fingerprint
    assert (
        verify_signature(result.manifest, result.signature, public_key=keyring.public_key_b64)
        == result.fingerprint
    )

    local = _dump(storage, "snap-1", tmp_path / "snap-1")
    verified = verify_snapshot_dir(local, public_key=keyring.public_key_b64)
    assert verified.rows == 7 and len(verified.files_checked) == 2
    index = MembershipIndex.from_path(local / "membership.bin")
    assert index.contains_key(keyring.hmac_key, "user1@example.org")
    assert not index.contains_key(keyring.hmac_key, "broken")
    manifest_in_storage = json.loads(
        storage.get_bytes(snapshot_prefix(WS, "snap-1") + "manifest.json")
    )
    assert manifest_in_storage == result.manifest


def test_seal_never_overwrites(keyring: WorkspaceKeyring, catalog: Catalog) -> None:
    storage = MemoryStorage()
    seal(_rows(), spec=_spec("snap-1", catalog=catalog), storage=storage, keyring=keyring)
    with pytest.raises(ValidationFailed, match="never overwrites"):
        seal(_rows(), spec=_spec("snap-1", catalog=catalog), storage=storage, keyring=keyring)


def test_derived_child_inherits_rows_minus_removed(
    keyring: WorkspaceKeyring, catalog: Catalog, tmp_path: Path
) -> None:
    storage = MemoryStorage()
    parent = seal(_rows(), spec=_spec("parent", catalog=catalog), storage=storage, keyring=keyring)
    parent_membership = storage.get_bytes(snapshot_prefix(WS, "parent") + "membership.bin")
    remove = {keyring.membership_hmac("user3@example.org")}
    rows = rows_from_parquet(
        storage,
        snapshot_prefix(WS, "parent"),
        parent.files,
        parent.columns,
        executed_at=parent.executed_at,
        chunk_rows=2,
    )
    filtered = filter_rows(
        rows, key_index=0, keyring=keyring, key_type="email", default_country=None, remove=remove
    )
    child = seal(
        filtered,
        spec=_spec(
            "child",
            parent_id="parent",
            catalog=catalog,
            derivation={"type": "remove_keys", "reason": "deletion_request"},
        ),
        storage=storage,
        keyring=keyring,
        parent_membership=parent_membership,
    )
    assert child.row_count == 6
    assert child.report["diff"] == {"parent_id": "parent", "added": 0, "removed": 1, "unchanged": 6}
    assert child.manifest["derivation"]["type"] == "remove_keys"
    local = _dump(storage, "child", tmp_path / "child")
    assert verify_snapshot_dir(local, public_key=keyring.public_key_b64).rows == 6
    index = MembershipIndex.from_path(local / "membership.bin")
    assert not index.contains_key(keyring.hmac_key, "user3@example.org")


def test_tampered_part_is_refused_when_deriving(
    keyring: WorkspaceKeyring, catalog: Catalog
) -> None:
    storage = MemoryStorage()
    parent = seal(_rows(), spec=_spec("parent", catalog=catalog), storage=storage, keyring=keyring)
    key = snapshot_prefix(WS, "parent") + parent.files[0]["path"]
    data = storage.get_bytes(key)
    storage.delete(key)
    storage.put_bytes(key, data[:-1] + bytes([data[-1] ^ 1]))
    rows = rows_from_parquet(
        storage,
        snapshot_prefix(WS, "parent"),
        parent.files,
        parent.columns,
        executed_at=parent.executed_at,
    )
    with pytest.raises(ValidationFailed, match="hash mismatch"):
        list(rows)


def test_empty_snapshot_still_has_a_part(keyring: WorkspaceKeyring) -> None:
    def rows():
        yield StreamHeader(executed_at=datetime.now(UTC), columns=COLUMNS)

    storage = MemoryStorage()
    result = seal(rows(), spec=_spec("empty"), storage=storage, keyring=keyring)
    assert result.row_count == 0 and len(result.files) == 1 and result.files[0]["rows"] == 0
    assert "the snapshot is empty" in result.warnings
    assert result.report["suppressed"] is True


def test_missing_key_column(keyring: WorkspaceKeyring) -> None:
    def rows():
        yield StreamHeader(
            executed_at=datetime.now(UTC), columns=[ColumnInfo("x", "text", "string")]
        )

    with pytest.raises(ValidationFailed, match="key column"):
        seal(rows(), spec=_spec("bad"), storage=MemoryStorage(), keyring=keyring)


def test_verification_error_type_is_shared() -> None:
    assert issubclass(VerificationError, Exception)
