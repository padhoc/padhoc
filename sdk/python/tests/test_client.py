"""Client behaviour with a mocked HTTP transport."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from padhoc import Client, VerificationError
from padhoc.errors import ApiError


def _grant_payload(fixtures_dir: Path, manifest: dict, signature: dict) -> dict:
    return {
        "grant_id": "g1",
        "fingerprint": signature["fingerprint"],
        "manifest": manifest,
        "signature": signature,
        "files": [
            {"path": "data/part-00000.parquet", "url": "https://files.test/part"},
            {"path": "membership.bin", "url": "https://files.test/membership"},
        ],
    }


def _transport(
    fixtures_dir: Path, manifest: dict, signature: dict, *, corrupt: bool = False
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/me":
            return httpx.Response(200, json={"workspace": {"id": "ws1"}})
        if request.url.path.endswith("/grants"):
            assert request.headers["authorization"].startswith("Bearer ")
            return httpx.Response(200, json=_grant_payload(fixtures_dir, manifest, signature))
        if request.url.host == "files.test":
            if request.url.path == "/part":
                data = (fixtures_dir / "data" / "part-00000.parquet").read_bytes()
                if corrupt:
                    data = data[:-1] + bytes([data[-1] ^ 1])
                return httpx.Response(200, content=data)
            return httpx.Response(200, content=(fixtures_dir / "membership.bin").read_bytes())
        if request.url.path.endswith("/preview"):
            return httpx.Response(
                422,
                json={
                    "error": {
                        "code": "query_rejected",
                        "message": "nope",
                        "details": {"problems": []},
                    }
                },
            )
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "no"}})

    return httpx.MockTransport(handler)


def test_fetch_snapshot_verifies(
    fixtures_dir: Path, manifest: dict, signature: dict, tmp_path: Path
) -> None:
    transport = _transport(fixtures_dir, manifest, signature)
    client = Client("https://padhoc.test", "ph_service_x", transport=transport)
    fetched = client.fetch_snapshot("snap", tmp_path / "out", public_key=signature["public_key"])
    assert fetched.fingerprint == signature["fingerprint"]
    assert (tmp_path / "out" / "manifest.json").is_file()
    assert json.loads((tmp_path / "out" / "signature.json").read_text())["algorithm"] == "ed25519"
    assert fetched.to_arrow().num_rows == 4


def test_fetch_snapshot_rejects_corrupt_download(
    fixtures_dir: Path, manifest: dict, signature: dict, tmp_path: Path
) -> None:
    transport = _transport(fixtures_dir, manifest, signature, corrupt=True)
    client = Client("https://padhoc.test", "ph_service_x", transport=transport)
    with pytest.raises(VerificationError, match="hash mismatch"):
        client.fetch_snapshot("snap", tmp_path / "out")
    assert not (tmp_path / "out" / "data" / "part-00000.parquet").exists()


def test_api_error_envelope(fixtures_dir: Path, manifest: dict, signature: dict) -> None:
    client = Client(
        "https://padhoc.test",
        "ph_agent_x",
        workspace_id="ws1",
        transport=_transport(fixtures_dir, manifest, signature),
    )
    with pytest.raises(ApiError) as excinfo:
        client.preview_query("src", "SELECT 1", "marketing")
    assert excinfo.value.status == 422 and excinfo.value.code == "query_rejected"


def test_agent_methods_send_definitions() -> None:
    sent: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"ok": True})

    client = Client(
        "https://padhoc.test",
        "ph_agent_x",
        workspace_id="ws1",
        transport=httpx.MockTransport(handler),
    )
    where = [{"field": "country", "in": ["NL", "BE"]}]
    client.analyze("src", "analysis", ["people"], by=["tier"], where=where)
    client.preview("src", "marketing", definition={"where": where})
    client.create_snapshot("src", None, "marketing", definition={"where": where})
    client.deliver_snapshot("snap", "brevo", "NL and BE", rationale="why", questions=["3"])
    assert sent == [
        (
            "/api/v1/workspaces/ws1/questions",
            {
                "source_id": "src",
                "purpose": "analysis",
                "measures": ["people"],
                "by": ["tier"],
                "where": where,
            },
        ),
        (
            "/api/v1/workspaces/ws1/preview",
            {"source_id": "src", "purpose": "marketing", "definition": {"where": where}},
        ),
        (
            "/api/v1/workspaces/ws1/snapshots",
            {"source_id": "src", "purpose": "marketing", "definition": {"where": where}},
        ),
        (
            "/api/v1/workspaces/ws1/deliveries",
            {
                "snapshot_id": "snap",
                "destination": "brevo",
                "list_name": "NL and BE",
                "rationale": "why",
                "questions": ["3"],
            },
        ),
    ]
