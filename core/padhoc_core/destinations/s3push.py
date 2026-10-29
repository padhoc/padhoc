"""Push a snapshot to a customer-owned bucket (Parquet or CSV), with manifest and signature."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from padhoc_core.destinations.convert import write_csv
from padhoc_core.storage import S3Config, S3Storage


def push(
    *,
    config: dict[str, Any],
    credentials: dict[str, Any],
    snapshot_number: int,
    list_name: str,
    parts: list[Path],
    columns: list[str],
    manifest: dict[str, Any],
    signature: dict[str, Any],
    tmp: Path,
    rendition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target = S3Storage(
        S3Config(
            endpoint=config["endpoint"],
            region=config.get("region", "us-east-1"),
            bucket=config["bucket"],
            access_key=credentials["access_key"],
            secret_key=credentials["secret_key"],
            path_style=bool(config.get("path_style", False)),
        )
    )
    prefix = config.get("prefix", "padhoc/").strip("/")
    base = (
        f"{prefix}/{snapshot_number}-{list_name}/" if prefix else f"{snapshot_number}-{list_name}/"
    )
    written: list[str] = []
    if rendition is not None:
        # Approved rendition parts leave byte for byte, with their own signed manifest.
        for part in parts:
            key = base + "data/" + part.name
            target.put_file(key, part, "text/csv")
            written.append(key)
        for name, document in (
            ("rendition.json", rendition["manifest"]),
            ("rendition.signature.json", rendition["signature"]),
        ):
            target.put_bytes(
                base + name,
                json.dumps(document, indent=2, ensure_ascii=False).encode("utf-8"),
                "application/json",
            )
            written.append(base + name)
    elif config.get("format", "parquet") == "csv":
        out = tmp / "data.csv"
        write_csv(parts, columns=columns, header=columns, out=out)
        target.put_file(base + "data.csv", out, "text/csv")
        written.append(base + "data.csv")
    else:
        for part in parts:
            key = base + "data/" + part.name
            target.put_file(key, part, "application/vnd.apache.parquet")
            written.append(key)
    target.put_bytes(
        base + "manifest.json",
        json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"),
        "application/json",
    )
    target.put_bytes(
        base + "signature.json", json.dumps(signature, indent=2).encode("utf-8"), "application/json"
    )
    written += [base + "manifest.json", base + "signature.json"]
    return {"bucket": config["bucket"], "objects": written}
