"""Synchronous delivery implementations, one per destination type."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sealpod_core.config import Settings
from sealpod_core.db.models import Destination, Snapshot
from sealpod_core.destinations import brevo, resend, s3push
from sealpod_core.destinations.convert import TempDir, download_parts, iter_records, write_csv
from sealpod_core.enums import DestinationType
from sealpod_core.errors import DestinationError
from sealpod_core.storage import Storage, delivery_prefix, snapshot_prefix


@dataclass(slots=True)
class Outcome:
    completed: bool
    external_ref: str | None = None
    result: dict[str, Any] = field(default_factory=dict)


def run(
    *,
    settings: Settings,
    storage: Storage,
    workspace_id: str,
    delivery_id: str,
    snapshot: Snapshot,
    destination: Destination,
    credentials: dict[str, Any],
    list_name: str,
    callback_secret: str | None,
) -> Outcome:
    columns = [c["name"] for c in (snapshot.schema or {}).get("columns", [])]
    prefix = snapshot_prefix(workspace_id, str(snapshot.id))
    with TempDir() as tmp:
        parts = download_parts(storage, prefix, list(snapshot.files or []), tmp)
        dest_type = DestinationType(destination.type)
        if dest_type == DestinationType.BREVO:
            mapping: dict[str, str] = dict(destination.attribute_mapping or {})
            selected = [snapshot.key_column, *[c for c in mapping if c != snapshot.key_column]]
            header = ["EMAIL", *[str(mapping[c]).upper() for c in selected[1:]]]
            csv_path = tmp / "contacts.csv"
            rows = write_csv(parts, columns=selected, header=header, out=csv_path)
            key = delivery_prefix(workspace_id, delivery_id) + "brevo.csv"
            storage.put_file(key, csv_path, "text/csv")
            file_url = storage.presign_get(
                key, settings.delivery_presign_ttl_seconds, filename="contacts.csv"
            )
            config = destination.config
            api_base, api_key = (
                str(config.get("api_base", "https://api.brevo.com/v3")),
                str(credentials["api_key"]),
            )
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
                    "rows": rows,
                },
            )

        if dest_type == DestinationType.RESEND:
            mapping = dict(destination.attribute_mapping or {})
            first = next((c for c, attr in mapping.items() if attr == "first_name"), None)
            last = next((c for c, attr in mapping.items() if attr == "last_name"), None)
            wanted = [snapshot.key_column, *[c for c in (first, last) if c]]
            config = destination.config
            api_base, api_key = (
                str(config.get("api_base", "https://api.resend.com")),
                str(credentials["api_key"]),
            )

            def contacts() -> Any:
                for batch in iter_records(parts, wanted):
                    for record in batch:
                        yield {
                            "email": record[snapshot.key_column],
                            "first_name": record.get(first) if first else None,
                            "last_name": record.get(last) if last else None,
                        }

            counts = resend.push_contacts(api_base, api_key, str(config["audience_id"]), contacts())
            return Outcome(completed=True, result={"resend": counts})

        if dest_type == DestinationType.S3:
            result = s3push.push(
                config=destination.config,
                credentials=credentials,
                snapshot_number=snapshot.number,
                list_name=brevo.safe_list_name(snapshot.number, list_name)[
                    len(f"sealpod-{snapshot.number}-") :
                ]
                or "snapshot",
                parts=parts,
                columns=columns,
                manifest=snapshot.manifest or {},
                signature=snapshot.signature or {},
                tmp=tmp,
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
