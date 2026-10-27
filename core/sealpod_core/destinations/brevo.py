"""Brevo (contacts import).

Safe defaults from the briefing: contacts are matched on e-mail, ``updateExistingContacts`` is
on, ``emptyContactsAttributes`` is always off, attributes only go through an explicit mapping,
and Sealpod never touches ``emailBlacklist``. By default every snapshot lands in a fresh list
named ``sealpod-{number}-{list_name}`` so existing contacts are only *added* to a list.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from sealpod_core.errors import DestinationError

TIMEOUT = 30.0


def _client(api_base: str, api_key: str) -> httpx.Client:
    return httpx.Client(
        base_url=api_base.rstrip("/"),
        headers={"api-key": api_key, "accept": "application/json"},
        timeout=TIMEOUT,
    )


def _raise_for(response: httpx.Response, what: str) -> None:
    if response.status_code >= 400:
        try:
            body = response.json()
        except ValueError:
            body = response.text
        raise DestinationError(
            f"Brevo {what} failed ({response.status_code}): {body}",
            details={"status": response.status_code},
        )


def list_attributes(api_base: str, api_key: str) -> set[str]:
    with _client(api_base, api_key) as client:
        response = client.get("/contacts/attributes")
        _raise_for(response, "attributes lookup")
        return {str(item["name"]).upper() for item in response.json().get("attributes", [])}


def check_mapping(api_base: str, api_key: str, mapping: dict[str, str]) -> dict[str, Any]:
    """Attributes that do not exist in the account are silently ignored by Brevo; refuse early."""
    wanted = {str(name).upper() for name in mapping.values()}
    existing = list_attributes(api_base, api_key)
    missing = sorted(wanted - existing - {"EMAIL"})
    if missing:
        raise DestinationError(
            f"Brevo account has no attributes {missing}; create them first or fix the mapping",
            code="brevo_attributes_missing",
            details={"missing": missing},
        )
    return {"attributes_checked": sorted(wanted), "ok": True}


def safe_list_name(number: int, list_name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _.-]+", "-", list_name).strip()[:60]
    return f"sealpod-{number}-{cleaned}"


def create_list(api_base: str, api_key: str, name: str, folder_id: int | None) -> int:
    with _client(api_base, api_key) as client:
        if folder_id is None:
            folders = client.get("/contacts/folders", params={"limit": 1})
            _raise_for(folders, "folder lookup")
            items = folders.json().get("folders", [])
            if not items:
                created = client.post("/contacts/folders", json={"name": "Sealpod"})
                _raise_for(created, "folder creation")
                folder_id = int(created.json()["id"])
            else:
                folder_id = int(items[0]["id"])
        response = client.post("/contacts/lists", json={"name": name, "folderId": folder_id})
        _raise_for(response, "list creation")
        return int(response.json()["id"])


def import_contacts(
    api_base: str,
    api_key: str,
    *,
    file_url: str,
    list_ids: list[int],
    notify_url: str | None,
    update_existing: bool,
) -> str:
    body: dict[str, Any] = {
        "fileUrl": file_url,
        "listIds": list_ids,
        "updateExistingContacts": bool(update_existing),
        "emptyContactsAttributes": False,
    }
    if notify_url:
        body["notifyUrl"] = notify_url
    with _client(api_base, api_key) as client:
        response = client.post("/contacts/import", json=body)
        _raise_for(response, "import")
        return str(response.json().get("processId"))


def get_process(api_base: str, api_key: str, process_id: str) -> dict[str, Any]:
    with _client(api_base, api_key) as client:
        response = client.get(f"/processes/{process_id}")
        _raise_for(response, "process lookup")
        return dict(response.json())
