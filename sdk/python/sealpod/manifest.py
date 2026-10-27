"""Light structural validation of a manifest (the JSON Schema in spec/ is authoritative)."""

from __future__ import annotations

from typing import Any

MANIFEST_VERSION = "1.0"

REQUIRED_TOP_LEVEL = (
    "sealpod_manifest_version",
    "snapshot_id",
    "workspace_id",
    "created_at",
    "sealed_at",
    "source",
    "purpose",
    "query",
    "key",
    "dedupe",
    "schema",
    "rows",
    "files",
    "membership_index",
    "retention",
)


def validate_manifest_shape(manifest: Any) -> None:
    """Raise ``ValueError`` when required fields are missing or malformed."""
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be a JSON object")
    missing = [key for key in REQUIRED_TOP_LEVEL if key not in manifest]
    if missing:
        raise ValueError(f"manifest is missing fields: {', '.join(missing)}")
    major = str(manifest["sealpod_manifest_version"]).split(".")[0]
    if major != MANIFEST_VERSION.split(".", maxsplit=1)[0]:
        raise ValueError(f"unsupported manifest version {manifest['sealpod_manifest_version']}")
    files = manifest["files"]
    if not isinstance(files, list):
        raise ValueError("manifest.files must be a list")
    for entry in files:
        for field in ("path", "sha256", "size", "rows", "format"):
            if field not in entry:
                raise ValueError(f"manifest.files entry is missing {field}")
    index = manifest["membership_index"]
    for field in ("path", "sha256", "entries", "algorithm"):
        if field not in index:
            raise ValueError(f"manifest.membership_index is missing {field}")
