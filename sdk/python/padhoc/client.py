"""HTTP client for the Padhoc REST API.

Two audiences use it:

* **Consumers** with a service token call :meth:`Client.fetch_snapshot`, which requests a
  grant, downloads every file, verifies hashes and signature and only then returns.
* **Agents** (or scripts acting as one) with an agent token call the thin wrappers
  around the agent endpoints: ``describe_source``, ``preview_query``, ``create_snapshot``…
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from padhoc.errors import ApiError, VerificationError
from padhoc.signing import verify_signature
from padhoc.verify import safe_join

DEFAULT_TIMEOUT = 60.0
RENDITION_SPEC = "padhoc-rendition/1"


@dataclass(slots=True)
class FetchedSnapshot:
    snapshot_id: str
    fingerprint: str
    directory: Path
    manifest: dict[str, Any]

    @property
    def data_files(self) -> list[Path]:
        return [self.directory / entry["path"] for entry in self.manifest["files"]]

    def to_arrow(self) -> Any:
        """Load every Parquet part into one ``pyarrow.Table`` (needs ``padhoc[arrow]``)."""
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("to_arrow() needs pyarrow: pip install 'padhoc[arrow]'") from exc
        tables = [pq.read_table(path) for path in self.data_files]
        return pa.concat_tables(tables) if tables else pa.table({})

    def to_pandas(self) -> Any:
        return self.to_arrow().to_pandas()


@dataclass(slots=True)
class RedeemedDelivery:
    """An approved rendition, verified and on disk in the agent's sandbox (ADR 0009)."""

    delivery_id: str
    fingerprint: str
    directory: Path
    manifest: dict[str, Any]
    destination: dict[str, Any]

    @property
    def files(self) -> list[Path]:
        return [self.directory / entry["path"] for entry in self.manifest["files"]]

    @property
    def header(self) -> list[str]:
        return list(self.manifest["header"])

    @property
    def row_count(self) -> int:
        return int(self.manifest["rows"]["count"])

    def iter_rows(self) -> Iterator[list[str]]:
        """Every row of every part, without the header."""
        for path in self.files:
            with path.open(newline="", encoding="utf-8") as handle:
                reader = csv.reader(handle)
                next(reader, None)
                yield from reader

    def batches(self, size: int) -> Iterator[list[list[str]]]:
        """Rows in batches of ``size`` (Meta takes 10,000 per request, Klaviyo 10,000 per job,
        ActiveCampaign 250)."""
        batch: list[list[str]] = []
        for row in self.iter_rows():
            batch.append(row)
            if len(batch) >= size:
                yield batch
                batch = []
        if batch:
            yield batch


class Client:
    """Synchronous client. Use one instance per token."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        workspace_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._http = httpx.Client(
            base_url=f"{self.base_url}/api/v1",
            headers={"Authorization": f"Bearer {token}", "User-Agent": "padhoc-python-sdk/0.1"},
            timeout=timeout,
            transport=transport,
        )
        self._workspace_id = workspace_id
        self._transport = transport

    # -- plumbing -------------------------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._http.request(method, path, **kwargs)
        if response.status_code >= 400:
            try:
                body = response.json()
            except ValueError:
                body = {"error": {"code": "http_error", "message": response.text}}
            error = body.get("error", body)
            raise ApiError(
                response.status_code,
                str(error.get("code", "http_error")),
                str(error.get("message", response.text)),
                error.get("details"),
            )
        if response.status_code == 204:
            return None
        return response.json()

    @property
    def workspace_id(self) -> str:
        if self._workspace_id is None:
            me = self._request("GET", "/me")
            self._workspace_id = str(me["workspace"]["id"])
        return self._workspace_id

    def _ws(self, path: str) -> str:
        return f"/workspaces/{self.workspace_id}{path}"

    # -- agent endpoints ------------------------------------------------------------------

    def list_sources(self) -> list[dict[str, Any]]:
        return list(self._request("GET", self._ws("/sources"))["items"])

    def describe_source(self, source_id: str) -> dict[str, Any]:
        return dict(self._request("GET", self._ws(f"/sources/{source_id}/describe")))

    def get_dataset(self, source_id: str, dataset: str) -> dict[str, Any]:
        return dict(self._request("GET", self._ws(f"/sources/{source_id}/datasets/{dataset}")))

    def analyze(
        self,
        source_id: str,
        purpose: str,
        measures: list[str],
        *,
        by: list[str] | None = None,
        where: list[dict[str, Any]] | None = None,
        dataset: str | None = None,
    ) -> dict[str, Any]:
        """Ask a question: protected totals per group, never rows (ADR 0013)."""
        body: dict[str, Any] = {"source_id": source_id, "purpose": purpose, "measures": measures}
        if by:
            body["by"] = by
        if where:
            body["where"] = where
        if dataset:
            body["dataset"] = dataset
        return dict(self._request("POST", self._ws("/questions"), json=body))

    def preview(
        self,
        source_id: str,
        purpose: str,
        *,
        definition: dict[str, Any] | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        """Try a list given as a structured ``definition`` (or SQL where the source allows it)."""
        body: dict[str, Any] = {"source_id": source_id, "purpose": purpose}
        if definition is not None:
            body["definition"] = definition
        if query is not None:
            body["query"] = query
        return dict(self._request("POST", self._ws("/preview"), json=body))

    def preview_query(self, source_id: str, query: str, purpose: str) -> dict[str, Any]:
        return self.preview(source_id, purpose, query=query)

    def create_snapshot(
        self,
        source_id: str,
        query: str | None,
        purpose: str,
        *,
        definition: dict[str, Any] | None = None,
        ttl_days: int | None = None,
        parent_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """Seal a list: SQL in ``query`` or, with ``query=None``, a structured ``definition``."""
        body: dict[str, Any] = {"source_id": source_id, "purpose": purpose}
        if query is not None:
            body["query"] = query
        if definition is not None:
            body["definition"] = definition
        if ttl_days is not None:
            body["ttl_days"] = ttl_days
        if parent_id is not None:
            body["parent_id"] = parent_id
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        return dict(self._request("POST", self._ws("/snapshots"), json=body, headers=headers))

    def get_snapshot(self, snapshot_id: str) -> dict[str, Any]:
        return dict(self._request("GET", self._ws(f"/snapshots/{snapshot_id}")))

    def list_snapshots(self, **params: Any) -> list[dict[str, Any]]:
        return list(self._request("GET", self._ws("/snapshots"), params=params)["items"])

    def list_destinations(self) -> list[dict[str, Any]]:
        return list(self._request("GET", self._ws("/destinations"))["items"])

    def deliver_snapshot(
        self,
        snapshot_id: str,
        destination: str,
        list_name: str,
        *,
        rationale: str | None = None,
        questions: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        """``rationale`` and ``questions`` (ids or numbers) tell the approver why."""
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        body: dict[str, Any] = {
            "snapshot_id": snapshot_id,
            "destination": destination,
            "list_name": list_name,
        }
        if rationale:
            body["rationale"] = rationale
        if questions:
            body["questions"] = questions
        return dict(self._request("POST", self._ws("/deliveries"), json=body, headers=headers))

    def propose_segment(
        self,
        source_id: str,
        slug: str,
        name: str,
        definition: str,
        datasets: list[str],
        *,
        description: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Propose a SQL condition as a segment; it works only after an admin publishes it."""
        body: dict[str, Any] = {
            "source_id": source_id,
            "slug": slug,
            "name": name,
            "definition": definition,
            "datasets": datasets,
        }
        if description:
            body["description"] = description
        if note:
            body["note"] = note
        return dict(self._request("POST", self._ws("/segments/proposals"), json=body))

    def get_delivery(self, delivery_id: str) -> dict[str, Any]:
        return dict(self._request("GET", self._ws(f"/deliveries/{delivery_id}")))

    # -- consumer endpoints ---------------------------------------------------------------

    def request_grant(self, snapshot_id: str) -> dict[str, Any]:
        """Ask for short-lived download URLs. Needs a service token with an approved delivery."""
        return dict(self._request("POST", self._ws(f"/snapshots/{snapshot_id}/grants"), json={}))

    def fetch_snapshot(
        self,
        snapshot_id: str,
        dest: str | Path,
        *,
        public_key: str | None = None,
    ) -> FetchedSnapshot:
        """Download and verify a snapshot into ``dest``. Raises before returning anything on mismatch."""
        grant = self.request_grant(snapshot_id)
        manifest = grant["manifest"]
        signature_doc = grant["signature"]
        fp = verify_signature(manifest, signature_doc, public_key=public_key)

        root = Path(dest)
        root.mkdir(parents=True, exist_ok=True)
        (root / "manifest.json").write_bytes(
            json.dumps(manifest, indent=2, ensure_ascii=False).encode()
        )
        (root / "signature.json").write_bytes(json.dumps(signature_doc, indent=2).encode())

        expected = {entry["path"]: entry for entry in manifest["files"]}
        expected[manifest["membership_index"]["path"]] = manifest["membership_index"]
        self._download_verified(grant["files"], expected, root)

        return FetchedSnapshot(
            snapshot_id=str(manifest["snapshot_id"]),
            fingerprint=fp,
            directory=root,
            manifest=manifest,
        )

    def _download_verified(
        self, files: list[dict[str, str]], expected: dict[str, dict[str, Any]], root: Path
    ) -> None:
        """Stream every expected file into ``root`` and check hash and size; delete on mismatch.

        The paths come from the server's manifest. Every one must stay inside ``root``, checked
        for all of them before any file is created, written or deleted."""
        urls: dict[str, str] = {entry["path"]: entry["url"] for entry in files}
        targets = {rel_path: safe_join(root, rel_path) for rel_path in expected}
        with httpx.Client(timeout=self._http.timeout, transport=self._transport) as downloader:
            for rel_path, entry in expected.items():
                url = urls.get(rel_path)
                if url is None:
                    raise VerificationError(f"grant did not include a URL for {rel_path}")
                target = targets[rel_path]
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                size = 0
                with downloader.stream("GET", url) as response, target.open("wb") as handle:
                    response.raise_for_status()
                    for chunk in response.iter_bytes():
                        digest.update(chunk)
                        size += len(chunk)
                        handle.write(chunk)
                if digest.hexdigest() != entry["sha256"]:
                    target.unlink(missing_ok=True)
                    raise VerificationError(f"hash mismatch for {rel_path}")
                if "size" in entry and size != int(entry["size"]):
                    target.unlink(missing_ok=True)
                    raise VerificationError(f"size mismatch for {rel_path}")

    # -- agent-carried deliveries (ADR 0009) ----------------------------------------------

    def request_delivery_grant(self, delivery_id: str) -> dict[str, Any]:
        """A single-use grant for an approved delivery to an agent destination."""
        return dict(self._request("POST", self._ws(f"/deliveries/{delivery_id}/grants"), json={}))

    def redeem_delivery_grant(
        self, grant: str, dest: str | Path, *, public_key: str | None = None
    ) -> RedeemedDelivery:
        """Redeem a delivery grant inside the agent's sandbox. Downloads the approved rendition,
        checks signature, hashes and sizes, and raises before returning anything on mismatch.

        Keep what this returns out of the model's context: report counts, not rows.
        """
        redeemed = self._request("POST", self._ws("/grants/redeem"), json={"grant": grant})
        manifest = redeemed["manifest"]
        signature_doc = redeemed["signature"]
        if manifest.get("spec") != RENDITION_SPEC:
            raise VerificationError(f"not a rendition manifest: {manifest.get('spec')!r}")
        server_key = redeemed.get("public_key")
        if public_key is None and server_key and signature_doc.get("public_key") != server_key:
            raise VerificationError("rendition is not signed with the workspace key")
        fp = verify_signature(manifest, signature_doc, public_key=public_key)
        if fp != redeemed["fingerprint"]:
            raise VerificationError("fingerprint does not match the approved rendition")

        root = Path(dest)
        root.mkdir(parents=True, exist_ok=True)
        (root / "manifest.json").write_bytes(
            json.dumps(manifest, indent=2, ensure_ascii=False).encode()
        )
        (root / "signature.json").write_bytes(json.dumps(signature_doc, indent=2).encode())
        self._download_verified(
            redeemed["files"], {entry["path"]: entry for entry in manifest["files"]}, root
        )
        return RedeemedDelivery(
            delivery_id=str(redeemed["delivery_id"]),
            fingerprint=fp,
            directory=root,
            manifest=manifest,
            destination=dict(redeemed.get("destination") or {}),
        )

    def confirm_delivery(
        self,
        delivery_id: str,
        outcome: str,
        *,
        platform_ref: str | None = None,
        counts: dict[str, int] | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        """Report the platform's answer: counts and a reference, never rows."""
        return dict(
            self._request(
                "POST",
                self._ws(f"/deliveries/{delivery_id}/confirm"),
                json={
                    "outcome": outcome,
                    "platform_ref": platform_ref,
                    "counts": counts,
                    "note": note,
                },
            )
        )
