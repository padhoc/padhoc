"""Synchronous delivery implementations, one per destination type.

Destinations with their own format send the approved rendition byte for byte (ADR 0009); only
Parquet to S3 sends the snapshot's own files. Pull and agent destinations are never pushed.
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from padhoc_core.config import Settings
from padhoc_core.db.models import Destination, Rendition, Snapshot
from padhoc_core.destinations import brevo, resend, s3push
from padhoc_core.destinations.convert import TempDir, download_parts, safe_name
from padhoc_core.enums import DestinationType
from padhoc_core.errors import DestinationError, ValidationFailed
from padhoc_core.renditions import rendition_prefix
from padhoc_core.storage import Storage, snapshot_prefix


@dataclass(slots=True)
class Outcome:
    completed: bool
    external_ref: str | None = None
    result: dict[str, Any] = field(default_factory=dict)


def _rendition_files(
    storage: Storage, workspace_id: str, rendition: Rendition, into: Path
) -> list[Path]:
    """Download the rendition's parts and check every hash before anything leaves."""
    prefix = rendition_prefix(workspace_id, str(rendition.snapshot_id), str(rendition.id))
    paths: list[Path] = []
    for entry in rendition.files or []:
        local = into / Path(entry["path"]).name
        storage.download_to(prefix + entry["path"], local)
        if hashlib.sha256(local.read_bytes()).hexdigest() != entry["sha256"]:
            raise ValidationFailed(f"hash mismatch for rendition file {entry['path']}")
        paths.append(local)
    return paths


def _csv_records(paths: list[Path]) -> Iterator[dict[str, str]]:
    for path in paths:
        with path.open(newline="", encoding="utf-8") as handle:
            yield from csv.DictReader(handle)


def run(
    *,
    settings: Settings,
    storage: Storage,
    workspace_id: str,
    delivery_id: str,
    snapshot: Snapshot,
    destination: Destination,
    rendition: Rendition | None,
    credentials: dict[str, Any],
    list_name: str,
    callback_secret: str | None,
) -> Outcome:
    dest_type = DestinationType(destination.type)
    config = destination.config
    if dest_type in (DestinationType.BREVO, DestinationType.RESEND) and rendition is None:
        raise DestinationError(f"{dest_type} deliveries need an approved rendition")

    if dest_type == DestinationType.BREVO:
        assert rendition is not None
        entry = (rendition.files or [])[0]
        prefix = rendition_prefix(workspace_id, str(rendition.snapshot_id), str(rendition.id))
        file_url = storage.presign_get(
            prefix + entry["path"], settings.delivery_presign_ttl_seconds, filename="contacts.csv"
        )
        api_base = str(config.get("api_base", "https://api.brevo.com/v3"))
        api_key = str(credentials["api_key"])
        mapping: dict[str, str] = dict(destination.attribute_mapping or {})
        if mapping:
            brevo.check_mapping(api_base, api_key, mapping)
        list_id = config.get("list_id")
        if list_id is None:
            list_id = brevo.create_list(
                api_base,
                api_key,
                brevo.safe_list_name(snapshot.number, list_name),
                config.get("folder_id"),
            )
        notify_url = (
            f"{settings.base_url.rstrip('/')}/api/v1/callbacks/brevo/{delivery_id}/{callback_secret}"
            if callback_secret
            else None
        )
        process_id = brevo.import_contacts(
            api_base,
            api_key,
            file_url=file_url,
            list_ids=[int(list_id)],
            notify_url=notify_url,
            update_existing=bool(config.get("update_existing_contacts", True)),
        )
        return Outcome(
            completed=False,
            external_ref=process_id,
            result={
                "brevo_list_id": int(list_id),
                "brevo_process_id": process_id,
                "rows": rendition.row_count,
                "rendition_fingerprint": rendition.fingerprint,
            },
        )

    with TempDir() as tmp:
        if dest_type == DestinationType.RESEND:
            assert rendition is not None
            paths = _rendition_files(storage, workspace_id, rendition, tmp)

            def contacts() -> Iterator[dict[str, Any]]:
                for record in _csv_records(paths):
                    yield {
                        "email": record["email"],
                        "first_name": record.get("first_name") or None,
                        "last_name": record.get("last_name") or None,
                    }

            counts = resend.push_contacts(
                str(config.get("api_base", "https://api.resend.com")),
                str(credentials["api_key"]),
                str(config["audience_id"]),
                contacts(),
            )
            return Outcome(completed=True, result={"resend": counts})

        if dest_type == DestinationType.S3:
            if rendition is not None:
                parts = _rendition_files(storage, workspace_id, rendition, tmp)
                extra: dict[str, Any] | None = {
                    "manifest": rendition.manifest,
                    "signature": rendition.signature,
                }
            else:
                prefix = snapshot_prefix(workspace_id, str(snapshot.id))
                parts = download_parts(storage, prefix, list(snapshot.files or []), tmp)
                extra = None
            result = s3push.push(
                config=config,
                credentials=credentials,
                snapshot_number=snapshot.number,
                list_name=safe_name(list_name),
                parts=parts,
                columns=[c["name"] for c in (snapshot.schema or {}).get("columns", [])],
                manifest=snapshot.manifest or {},
                signature=snapshot.signature or {},
                tmp=tmp,
                rendition=extra,
            )
            return Outcome(completed=True, result=result)

    raise DestinationError(f"destination type {destination.type} is not pushed by the worker")


def brevo_status(
    *, destination: Destination, credentials: dict[str, Any], process_id: str
) -> dict[str, Any]:
    config = destination.config
    return brevo.get_process(
        str(config.get("api_base", "https://api.brevo.com/v3")),
        str(credentials["api_key"]),
        process_id,
    )
