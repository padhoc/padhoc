"""Renditions: a sealed snapshot rendered into one destination's format before anyone approves.

A recipe is declared data (name, version, params). Its hash goes into the rendition's signed
manifest together with the parent snapshot's fingerprint, so anyone can check which
transformation of which snapshot produced the bytes that left. Like ``sealing``, everything
here is synchronous and takes plain values, so it is tested without a database (ADR 0009).
"""

from __future__ import annotations

import csv
import hashlib
import json
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from padhoc.canonical import canonical_json
from padhoc.signing import sign_manifest
from padhoc_core.adapters.base import StreamHeader
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.destinations.convert import text_value
from padhoc_core.enums import DestinationType, Platform
from padhoc_core.errors import ValidationFailed
from padhoc_core.storage import Storage, snapshot_prefix

RENDITION_SPEC = "padhoc-rendition/1"
MANIFEST_FILE = "manifest.json"
SIGNATURE_FILE = "signature.json"

PLAIN_CSV = "plain_csv"
# A file of rows (ADR 0016): the listed columns of every row, also rows that name nobody.
ROWS_CSV = "rows_csv"
META_HASHED_CSV = "meta_hashed_csv"
GOOGLE_HASHED_CSV = "google_hashed_csv"
SHA256_CSV = "sha256_csv"
HASHED_RECIPES = frozenset({META_HASHED_CSV, GOOGLE_HASHED_CSV, SHA256_CSV})
RECIPE_NAMES = frozenset({PLAIN_CSV, *HASHED_RECIPES})

PLATFORM_RECIPES: dict[str, str] = {
    Platform.META: META_HASHED_CSV,
    Platform.GOOGLE: GOOGLE_HASHED_CSV,
    Platform.LINKEDIN: SHA256_CSV,
    Platform.TIKTOK: SHA256_CSV,
    Platform.KLAVIYO: PLAIN_CSV,
    Platform.ACTIVECAMPAIGN: PLAIN_CSV,
    Platform.OTHER: PLAIN_CSV,
}
PLATFORM_KEY_TYPES: dict[str, list[str]] = {
    Platform.META: ["email", "phone"],
    Platform.GOOGLE: ["email", "phone"],
    Platform.LINKEDIN: ["email"],
    Platform.TIKTOK: ["email", "phone"],
    Platform.KLAVIYO: ["email", "phone"],
    Platform.ACTIVECAMPAIGN: ["email"],
    Platform.OTHER: ["email", "phone", "id"],
}
_HASHED_HEADERS: dict[str, dict[str, str]] = {
    META_HASHED_CSV: {"email": "EMAIL", "phone": "PHONE"},
    GOOGLE_HASHED_CSV: {"email": "Email", "phone": "Phone"},
}
_GMAIL_DOMAINS = frozenset({"gmail.com", "googlemail.com"})


@dataclass(frozen=True, slots=True)
class Recipe:
    name: str
    version: int
    params: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "version": self.version, "params": self.params}

    @property
    def sha256(self) -> str:
        return hashlib.sha256(canonical_json(self.as_dict())).hexdigest()

    @property
    def hashed(self) -> bool:
        return self.name in HASHED_RECIPES

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Recipe:
        return cls(
            name=str(data["name"]), version=int(data["version"]), params=dict(data["params"])
        )


def _plain(columns: list[list[str]], *, single_file: bool = False) -> Recipe:
    return Recipe(PLAIN_CSV, 1, {"columns": columns, "single_file": single_file})


def recipe_for(
    *,
    dest_type: str,
    config: dict[str, Any],
    attribute_mapping: dict[str, str],
    key_column: str,
    key_type: str,
    columns: list[str],
    rows: bool = False,
) -> Recipe | None:
    """The recipe a destination applies to a snapshot, or ``None`` when the snapshot's own
    Parquet files leave unchanged (pull, S3 as Parquet) and the snapshot fingerprint suffices.

    ``rows`` marks a file of rows, whose ``columns`` are the ones that may leave."""
    mapping = {column: str(target) for column, target in attribute_mapping.items()}
    if rows:
        return _rows_recipe(dest_type, config, mapping, columns)
    mapped = [[column, target] for column, target in mapping.items() if column != key_column]
    if dest_type == DestinationType.BREVO:
        return _plain(
            [[key_column, "EMAIL"], *[[c, t.upper()] for c, t in mapped]], single_file=True
        )
    if dest_type == DestinationType.RESEND:
        names = [[key_column, "email"]]
        names += [[c, t] for c, t in mapped if t in ("first_name", "last_name")]
        return _plain(names, single_file=True)
    if dest_type == DestinationType.FEED:
        if mapping:
            return _plain(
                [[key_column, mapping.get(key_column, key_column)], *mapped], single_file=True
            )
        return _plain([[c, c] for c in columns], single_file=True)
    if dest_type == DestinationType.S3:
        if config.get("format") == "csv":
            return _plain([[c, c] for c in columns])
        return None
    if dest_type == DestinationType.AGENT:
        platform = str(config.get("platform", Platform.OTHER))
        name = str(config.get("recipe") or PLATFORM_RECIPES.get(platform, PLAIN_CSV))
        if name not in RECIPE_NAMES:
            raise ValidationFailed(f"unknown recipe {name!r}; supported: {sorted(RECIPE_NAMES)}")
        if name == PLAIN_CSV:
            return _plain([[key_column, mapping.get(key_column, key_type)], *mapped])
        if key_type not in ("email", "phone"):
            raise ValidationFailed(
                f"recipe {name} hashes e-mail addresses or phone numbers, not {key_type!r} keys",
                code="key_type_not_accepted",
            )
        params: dict[str, Any] = {"key_type": key_type}
        if name == SHA256_CSV:
            params["header"] = str(config.get("hash_header") or f"{key_type}_sha256")
        return Recipe(name, 1, params)
    return None


def _rows_recipe(
    dest_type: str, config: dict[str, Any], mapping: dict[str, str], columns: list[str]
) -> Recipe:
    """A file of rows leaves only as a rendition of its listed columns: the sealed Parquet
    holds the key and the row column, which stay inside (ADR 0016). So it goes only where a
    file goes, and always as CSV."""
    if dest_type == DestinationType.AGENT:
        platform = str(config.get("platform", Platform.OTHER))
        name = str(config.get("recipe") or PLATFORM_RECIPES.get(platform, PLAIN_CSV))
        reason = None if name == PLAIN_CSV else f"recipe {name} hashes one key per row"
    elif dest_type in (DestinationType.S3, DestinationType.FEED):
        reason = None
    elif dest_type == DestinationType.PULL:
        reason = "a pull destination hands out the sealed files as they are"
    else:
        reason = "an e-mail platform takes one person per row"
    if reason is not None:
        raise ValidationFailed(
            f"a file of rows cannot go to this destination: {reason}",
            code="rows_not_accepted",
            details={
                "hint": "send a file of rows to an S3, feed or agent destination with "
                "the plain recipe"
            },
        )
    pairs = [[column, mapping.get(column, column)] for column in columns]
    single = dest_type == DestinationType.FEED
    return Recipe(ROWS_CSV, 1, {"columns": pairs, "single_file": single})


# --- key normalization for ad platforms ---------------------------------------------------------


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def meta_value(value: str, key_type: str) -> str:
    """Meta: e-mail trimmed and lowercased; phone as digits with country code, no '+'."""
    if key_type == "email":
        return value.strip().lower()
    return "".join(ch for ch in value if ch.isdigit()).lstrip("0")


def google_value(value: str, key_type: str) -> str:
    """Google Customer Match: e-mail lowercased, dots removed from Gmail local parts;
    phone in E.164 with the leading '+'."""
    if key_type == "email":
        email = value.strip().lower()
        local, _, domain = email.partition("@")
        if domain in _GMAIL_DOMAINS:
            local = local.replace(".", "")
        return f"{local}@{domain}"
    digits = "".join(ch for ch in value if ch.isdigit()).lstrip("0")
    return f"+{digits}" if digits else ""


def plain_hash_value(value: str, key_type: str) -> str:
    """Generic SHA-256 lists: e-mail trimmed and lowercased; phone in E.164 with '+'."""
    if key_type == "email":
        return value.strip().lower()
    digits = "".join(ch for ch in value if ch.isdigit()).lstrip("0")
    return f"+{digits}" if digits else ""


_NORMALIZERS: dict[str, Callable[[str, str], str]] = {
    META_HASHED_CSV: meta_value,
    GOOGLE_HASHED_CSV: google_value,
    SHA256_CSV: plain_hash_value,
}

RowFn = Callable[[tuple[Any, ...]], list[str] | None]


def transformer(recipe: Recipe, names: list[str], key_column: str) -> tuple[list[str], RowFn]:
    """The output header and a function that turns one snapshot row into one output row
    (``None`` drops the row, which is counted as skipped)."""
    if key_column not in names:
        raise ValidationFailed(f"key column {key_column!r} is not in the snapshot")
    if recipe.name == ROWS_CSV:
        return _rows_transformer(recipe, names)
    if recipe.name == PLAIN_CSV:
        pairs = [(str(source), str(target)) for source, target in recipe.params["columns"]]
        missing = [source for source, _ in pairs if source not in names]
        if missing:
            raise ValidationFailed(f"recipe names columns not in the snapshot: {missing}")
        indexes = [names.index(source) for source, _ in pairs]
        key_index = names.index(key_column)

        def plain(row: tuple[Any, ...]) -> list[str] | None:
            if row[key_index] in (None, ""):
                return None
            return ["" if row[i] is None else text_value(row[i]) for i in indexes]

        return [target for _, target in pairs], plain

    key_type = str(recipe.params["key_type"])
    normalize = _NORMALIZERS[recipe.name]
    if recipe.name == SHA256_CSV:
        header = [str(recipe.params["header"])]
    else:
        header = [_HASHED_HEADERS[recipe.name][key_type]]
    key_index = names.index(key_column)

    def hashed(row: tuple[Any, ...]) -> list[str] | None:
        raw = row[key_index]
        if raw is None:
            return None
        normalized = normalize(str(raw), key_type)
        return [_sha256(normalized)] if normalized else None

    return header, hashed


def _rows_transformer(recipe: Recipe, names: list[str]) -> tuple[list[str], RowFn]:
    """Every row, rows that name nobody too; only the recipe's columns."""
    pairs = [(str(source), str(target)) for source, target in recipe.params["columns"]]
    missing = [source for source, _ in pairs if source not in names]
    if missing:
        raise ValidationFailed(f"recipe names columns not in the snapshot: {missing}")
    indexes = [names.index(source) for source, _ in pairs]

    def every(row: tuple[Any, ...]) -> list[str] | None:
        return ["" if row[i] is None else text_value(row[i]) for i in indexes]

    return [target for _, target in pairs], every


# --- rendering ----------------------------------------------------------------------------------


def rendition_prefix(workspace_id: str, snapshot_id: str, rendition_id: str) -> str:
    """Under the snapshot's prefix, so the data goes when the snapshot's data goes."""
    return f"{snapshot_prefix(workspace_id, snapshot_id)}renditions/{rendition_id}/"


@dataclass(slots=True)
class RenderInput:
    rendition_id: str
    workspace_id: str
    snapshot_id: str
    snapshot_number: int
    snapshot_fingerprint: str
    delivery_id: str
    destination: dict[str, Any]
    recipe: Recipe
    key_column: str
    key_type: str
    created_at: datetime
    expires_at: datetime
    part_rows: int = 250_000


@dataclass(slots=True)
class RenderResult:
    manifest: dict[str, Any]
    signature: dict[str, Any]
    fingerprint: str
    files: list[dict[str, Any]]
    header: list[str]
    row_count: int
    skipped_count: int
    sealed_at: datetime


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class _CsvParts:
    """CSV parts of at most ``part_rows`` rows, each with the header, uploaded when closed."""

    def __init__(
        self, storage: Storage, prefix: str, header: list[str], tmp: Path, part_rows: int | None
    ) -> None:
        self.storage, self.prefix, self.header, self.tmp = storage, prefix, header, tmp
        self.part_rows = part_rows
        self.files: list[dict[str, Any]] = []
        self._handle: Any = None
        self._writer: Any = None
        self._path: Path | None = None
        self._rows = 0

    def _open(self) -> None:
        self._path = self.tmp / f"part-{len(self.files):05d}.csv"
        self._handle = self._path.open("w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._handle, lineterminator="\n")
        self._writer.writerow(self.header)
        self._rows = 0

    def write(self, row: list[str]) -> None:
        if self._writer is None:
            self._open()
        self._writer.writerow(row)
        self._rows += 1
        if self.part_rows is not None and self._rows >= self.part_rows:
            self._close()

    def _close(self) -> None:
        if self._handle is None or self._path is None:
            return
        self._handle.close()
        rel = f"data/{self._path.name}"
        self.storage.put_file(self.prefix + rel, self._path, "text/csv")
        self.files.append(
            {
                "path": rel,
                "format": "csv",
                "sha256": _sha256_file(self._path),
                "size": self._path.stat().st_size,
                "rows": self._rows,
            }
        )
        self._path.unlink(missing_ok=True)
        self._handle = self._writer = self._path = None

    def finish(self) -> list[dict[str, Any]]:
        self._close()
        if not self.files:
            # An empty rendition still gets one file with the header.
            self._open()
            self._close()
        return self.files


def render(
    rows: Iterator[StreamHeader | list[tuple[Any, ...]]],
    *,
    spec: RenderInput,
    storage: Storage,
    keyring: WorkspaceKeyring,
) -> RenderResult:
    """Consume a snapshot's rows (header first) and store a sealed rendition."""
    first = next(rows)
    if not isinstance(first, StreamHeader):
        raise ValidationFailed("stream did not start with a header")
    names = [c.name for c in first.columns]
    header, transform = transformer(spec.recipe, names, spec.key_column)

    prefix = rendition_prefix(spec.workspace_id, spec.snapshot_id, spec.rendition_id)
    if storage.exists(prefix + MANIFEST_FILE):
        raise ValidationFailed(
            f"rendition {spec.rendition_id} already has a manifest; Padhoc never overwrites"
        )

    rendered = skipped = 0
    with tempfile.TemporaryDirectory(prefix="padhoc-render-") as tmp_name:
        single = bool(spec.recipe.params.get("single_file"))
        parts = _CsvParts(
            storage, prefix, header, Path(tmp_name), None if single else spec.part_rows
        )
        for chunk in rows:
            if isinstance(chunk, StreamHeader):
                continue
            for row in chunk:
                out = transform(row)
                if out is None:
                    skipped += 1
                    continue
                parts.write(out)
                rendered += 1
        files = parts.finish()

    sealed_at = datetime.now(UTC)
    manifest: dict[str, Any] = {
        "spec": RENDITION_SPEC,
        "rendition_id": spec.rendition_id,
        "workspace_id": spec.workspace_id,
        "snapshot": {
            "id": spec.snapshot_id,
            "number": spec.snapshot_number,
            "fingerprint": spec.snapshot_fingerprint,
        },
        "delivery_id": spec.delivery_id,
        "destination": spec.destination,
        "recipe": {**spec.recipe.as_dict(), "sha256": spec.recipe.sha256},
        "format": "csv",
        "header": header,
        "hashed": spec.recipe.hashed,
        "hash_algorithm": "sha256" if spec.recipe.hashed else None,
        "key": {"column": spec.key_column, "type": spec.key_type},
        "rows": {"count": rendered, "skipped": skipped},
        "files": files,
        "created_at": spec.created_at.isoformat(),
        "sealed_at": sealed_at.isoformat(),
        "expires_at": spec.expires_at.isoformat(),
    }
    signature = dict(sign_manifest(manifest, keyring.signing_key))
    storage.put_bytes(
        prefix + MANIFEST_FILE,
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
        "application/json",
    )
    storage.put_bytes(
        prefix + SIGNATURE_FILE, json.dumps(signature, indent=2).encode("utf-8"), "application/json"
    )
    return RenderResult(
        manifest=manifest,
        signature=signature,
        fingerprint=str(signature["fingerprint"]),
        files=files,
        header=header,
        row_count=rendered,
        skipped_count=skipped,
        sealed_at=sealed_at,
    )
