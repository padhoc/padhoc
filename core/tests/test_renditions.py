"""Renditions without a database: recipes per destination, platform normalization, and a
sealed snapshot rendered into a signed, hash-checked rendition."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta

import pytest

from padhoc import verify_signature
from padhoc_core.adapters.base import ColumnInfo, StreamHeader
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.errors import ValidationFailed
from padhoc_core.renditions import (
    GOOGLE_HASHED_CSV,
    META_HASHED_CSV,
    PLAIN_CSV,
    SHA256_CSV,
    Recipe,
    RenderInput,
    google_value,
    meta_value,
    recipe_for,
    render,
    rendition_prefix,
)
from padhoc_core.replay import rows_from_parquet
from padhoc_core.sealing import SealInput, seal
from padhoc_core.storage import MemoryStorage, snapshot_prefix

WS = "00000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 10, 29, 12, 0, tzinfo=UTC)
COLUMNS = [
    ColumnInfo("email", "text", "string"),
    ColumnInfo("first_name", "text", "string"),
    ColumnInfo("tier", "text", "string"),
]


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def test_platform_normalization() -> None:
    assert meta_value(" Fan.One@Example.org ", "email") == "fan.one@example.org"
    assert meta_value("+31612345678", "phone") == "31612345678"
    assert google_value("Fan.One@Gmail.com", "email") == "fanone@gmail.com"
    assert google_value("fan.one@example.org", "email") == "fan.one@example.org"
    assert google_value("+31612345678", "phone") == "+31612345678"


def _agent(platform: str, key_type: str = "email", **config: str) -> Recipe | None:
    return recipe_for(
        dest_type="agent",
        config={"platform": platform, "account": "x", **config},
        attribute_mapping={"first_name": "firstname"},
        key_column="email",
        key_type=key_type,
        columns=["email", "first_name", "tier"],
    )


def test_recipes_per_destination() -> None:
    def builtin(dest_type: str, config: dict[str, str]) -> Recipe | None:
        return recipe_for(
            dest_type=dest_type,
            config=config,
            attribute_mapping={"first_name": "first_name"},
            key_column="email",
            key_type="email",
            columns=["email", "first_name", "tier"],
        )

    brevo = builtin("brevo", {})
    assert brevo is not None and brevo.params["columns"] == [
        ["email", "EMAIL"],
        ["first_name", "FIRST_NAME"],
    ]
    assert brevo.params["single_file"] is True
    resend = builtin("resend", {})
    assert resend is not None and resend.params["columns"][0] == ["email", "email"]
    assert builtin("pull", {}) is None, "pull consumers get the snapshot's own files"
    assert builtin("s3", {"format": "parquet"}) is None
    s3_csv = builtin("s3", {"format": "csv"})
    assert s3_csv is not None and [c[0] for c in s3_csv.params["columns"]] == [
        "email",
        "first_name",
        "tier",
    ]

    meta = _agent("meta")
    assert meta is not None and meta.name == META_HASHED_CSV and meta.hashed
    assert (_agent("google") or meta).name == GOOGLE_HASHED_CSV
    linkedin = _agent("linkedin")
    assert linkedin is not None and linkedin.name == SHA256_CSV
    assert linkedin.params["header"] == "email_sha256"
    klaviyo = _agent("klaviyo")
    assert klaviyo is not None and klaviyo.name == PLAIN_CSV and not klaviyo.hashed
    assert klaviyo.params["columns"] == [["email", "email"], ["first_name", "firstname"]]
    assert (_agent("klaviyo", recipe=META_HASHED_CSV) or klaviyo).name == META_HASHED_CSV
    with pytest.raises(ValidationFailed):
        _agent("meta", key_type="id")
    with pytest.raises(ValidationFailed):
        _agent("other", recipe="sql_dump")
    assert meta.sha256 != (_agent("meta", key_type="phone") or meta).sha256


def _sealed(storage: MemoryStorage, keyring: WorkspaceKeyring, snapshot_id: str) -> dict:
    def rows():
        yield StreamHeader(executed_at=NOW, columns=COLUMNS)
        yield [
            ("Fan.One@Gmail.com", "Ann", "gold"),
            ("fan2@example.org", None, "silver"),
            ("fan3@example.org", "Cas", "bronze"),
        ]

    result = seal(
        rows(),
        spec=SealInput(
            snapshot_id=snapshot_id,
            snapshot_number=7,
            workspace_id=WS,
            parent_id=None,
            derivation=None,
            created_at=NOW,
            asof=NOW,
            source={"id": "src", "slug": "demo", "type": "postgres"},
            catalog_ref={},
            catalog=None,
            purpose="advertising",
            query_text="SELECT email, first_name, tier FROM fans",
            resolved_query="SELECT email, first_name, tier FROM padhoc.fans",
            query_sha256="0" * 64,
            key_column="email",
            key_type="email",
            default_country=None,
            ttl_days=7,
            expires_at=NOW + timedelta(days=7),
            k_anonymity=1,
        ),
        storage=storage,
        keyring=keyring,
    )
    return {"files": result.files, "columns": result.columns, "fingerprint": result.fingerprint}


def _render(
    storage: MemoryStorage,
    keyring: WorkspaceKeyring,
    snapshot_id: str,
    sealed: dict,
    recipe: Recipe,
    rendition_id: str = "r1",
):
    rows = rows_from_parquet(
        storage,
        snapshot_prefix(WS, snapshot_id),
        sealed["files"],
        sealed["columns"],
        executed_at=NOW,
    )
    return render(
        rows,
        spec=RenderInput(
            rendition_id=rendition_id,
            workspace_id=WS,
            snapshot_id=snapshot_id,
            snapshot_number=7,
            snapshot_fingerprint=sealed["fingerprint"],
            delivery_id="d1",
            destination={"slug": "fans-meta", "type": "agent", "platform": "meta"},
            recipe=recipe,
            key_column="email",
            key_type="email",
            created_at=NOW,
            expires_at=NOW + timedelta(days=7),
            part_rows=2,
        ),
        storage=storage,
        keyring=keyring,
    )


def _csv(
    storage: MemoryStorage, snapshot_id: str, rendition_id: str, files: list
) -> list[list[str]]:
    prefix = rendition_prefix(WS, snapshot_id, rendition_id)
    rows: list[list[str]] = []
    for entry in files:
        data = storage.get_bytes(prefix + entry["path"])
        assert hashlib.sha256(data).hexdigest() == entry["sha256"] and len(data) == entry["size"]
        parsed = list(csv.reader(io.StringIO(data.decode())))
        rows.extend(parsed[1:])
    return rows


def test_meta_rendition_is_hashed_signed_and_bound_to_the_snapshot(
    keyring: WorkspaceKeyring,
) -> None:
    storage = MemoryStorage()
    sealed = _sealed(storage, keyring, "s1")
    recipe = _agent("meta")
    assert recipe is not None
    result = _render(storage, keyring, "s1", sealed, recipe)

    assert result.header == ["EMAIL"] and result.row_count == 3 and result.skipped_count == 0
    assert len(result.files) == 2, "part_rows=2 splits three rows into two parts"
    hashes = sorted(row[0] for row in _csv(storage, "s1", "r1", result.files))
    assert hashes == sorted(
        _sha(e) for e in ("fan.one@gmail.com", "fan2@example.org", "fan3@example.org")
    )
    manifest = result.manifest
    assert manifest["snapshot"]["fingerprint"] == sealed["fingerprint"]
    assert manifest["recipe"]["sha256"] == recipe.sha256 and manifest["hashed"] is True
    prefix = rendition_prefix(WS, "s1", "r1")
    stored = json.loads(storage.get_bytes(prefix + "manifest.json"))
    signature = json.loads(storage.get_bytes(prefix + "signature.json"))
    assert verify_signature(stored, signature, public_key=keyring.public_key_b64) == (
        result.fingerprint
    )
    assert result.fingerprint != sealed["fingerprint"]


def test_google_and_plain_renditions(keyring: WorkspaceKeyring) -> None:
    storage = MemoryStorage()
    sealed = _sealed(storage, keyring, "s2")
    google = _agent("google")
    assert google is not None
    result = _render(storage, keyring, "s2", sealed, google, rendition_id="g")
    rows = _csv(storage, "s2", "g", result.files)
    assert result.header == ["Email"] and _sha("fanone@gmail.com") in {r[0] for r in rows}

    plain = _agent("klaviyo")
    assert plain is not None
    result = _render(storage, keyring, "s2", sealed, plain, rendition_id="p")
    rows = _csv(storage, "s2", "p", result.files)
    assert result.header == ["email", "firstname"]
    assert ["fan2@example.org", ""] in rows, "missing values become empty cells"
    assert all(len(row) == 2 for row in rows), "only the key and mapped columns leave"


def test_a_rendition_is_never_overwritten(keyring: WorkspaceKeyring) -> None:
    storage = MemoryStorage()
    sealed = _sealed(storage, keyring, "s3")
    recipe = _agent("meta")
    assert recipe is not None
    _render(storage, keyring, "s3", sealed, recipe, rendition_id="same")
    with pytest.raises(ValidationFailed):
        _render(storage, keyring, "s3", sealed, recipe, rendition_id="same")
