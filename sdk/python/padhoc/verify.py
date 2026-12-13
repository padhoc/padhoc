"""Offline verification of a snapshot directory."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from padhoc.errors import VerificationError
from padhoc.manifest import validate_manifest_shape
from padhoc.signing import verify_signature

MANIFEST_FILE = "manifest.json"
SIGNATURE_FILE = "signature.json"


@dataclass(slots=True)
class VerificationResult:
    ok: bool
    fingerprint: str
    snapshot_id: str
    rows: int
    files_checked: list[str] = field(default_factory=list)
    membership_checked: bool = False
    manifest: dict[str, Any] = field(default_factory=dict)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_join(root: Path, relative: str) -> Path:
    """``relative`` inside ``root``: refuses an absolute path, a ``..`` that escapes, or a link
    that leads out, as the TypeScript SDK's ``safeJoin`` does."""
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise VerificationError(f"manifest references a path outside the snapshot: {relative}")
    base = root.resolve()
    candidate = (base / relative).resolve()
    if base not in candidate.parents:
        raise VerificationError(f"manifest references a path outside the snapshot: {relative}")
    return candidate


def verify_snapshot_dir(
    directory: str | Path,
    *,
    public_key: str | None = None,
    require_data: bool = True,
) -> VerificationResult:
    """Verify manifest signature and every file hash in ``directory``.

    ``require_data=False`` accepts an expired snapshot whose Parquet files were removed but
    whose manifest, signature and membership index remain.
    """
    root = Path(directory)
    manifest_path = root / MANIFEST_FILE
    signature_path = root / SIGNATURE_FILE
    if not manifest_path.is_file() or not signature_path.is_file():
        raise VerificationError(f"{MANIFEST_FILE} and {SIGNATURE_FILE} are required in {root}")

    manifest = json.loads(manifest_path.read_text("utf-8"))
    signature_doc = json.loads(signature_path.read_text("utf-8"))
    try:
        validate_manifest_shape(manifest)
    except ValueError as exc:
        raise VerificationError(str(exc)) from exc

    fp = verify_signature(manifest, signature_doc, public_key=public_key)

    checked: list[str] = []
    for entry in manifest["files"]:
        path = safe_join(root, entry["path"])
        if not path.is_file():
            if require_data:
                raise VerificationError(f"missing data file {entry['path']}")
            continue
        if path.stat().st_size != int(entry["size"]):
            raise VerificationError(f"size mismatch for {entry['path']}")
        if _sha256_file(path) != entry["sha256"]:
            raise VerificationError(f"hash mismatch for {entry['path']}")
        checked.append(entry["path"])

    membership_checked = False
    index = manifest["membership_index"]
    index_path = safe_join(root, index["path"])
    if index_path.is_file():
        if _sha256_file(index_path) != index["sha256"]:
            raise VerificationError("hash mismatch for membership index")
        if index_path.stat().st_size != int(index["entries"]) * 32:
            raise VerificationError("membership index size does not match entry count")
        membership_checked = True
    elif require_data:
        raise VerificationError("missing membership index")

    return VerificationResult(
        ok=True,
        fingerprint=fp,
        snapshot_id=str(manifest["snapshot_id"]),
        rows=int(manifest["rows"]["count"]),
        files_checked=checked,
        membership_checked=membership_checked,
        manifest=manifest,
    )
