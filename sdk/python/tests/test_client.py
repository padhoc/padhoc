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


# Manifest paths come from the server. fetch and redeem wrote to root / path unchecked: a '..'
# or an absolute path wrote anywhere the process could, and a hash mismatch then deleted that
# file. Every path must now stay inside the destination, checked before anything is written.

PART = "https://files.test/part"
MEMBERSHIP = "https://files.test/membership"


def _escape_client(handler: object) -> Client:
    return Client(
        "https://padhoc.test",
        "t",
        workspace_id="ws1",
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )


def _fetch_with_paths(
    fixtures_dir: Path, manifest: dict, part_path: str, member_path: str, out: Path
) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from padhoc.signing import sign_manifest

    signature = sign_manifest(manifest, Ed25519PrivateKey.generate())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/grants"):
            return httpx.Response(
                200,
                json={
                    "grant_id": "g1",
                    "fingerprint": signature["fingerprint"],
                    "manifest": manifest,
                    "signature": signature,
                    "files": [
                        {"path": part_path, "url": PART},
                        {"path": member_path, "url": MEMBERSHIP},
                    ],
                },
            )
        if request.url.host == "files.test":
            name = "data/part-00000.parquet" if request.url.path == "/part" else "membership.bin"
            return httpx.Response(200, content=(fixtures_dir / name).read_bytes())
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "no"}})

    _escape_client(handler).fetch_snapshot("snap", out)


def test_fetch_keeps_manifest_paths_inside_the_destination(
    fixtures_dir: Path, manifest: dict, tmp_path: Path
) -> None:
    import copy

    out = tmp_path / "out"
    _fetch_with_paths(
        fixtures_dir, copy.deepcopy(manifest), "data/part-00000.parquet", "membership.bin", out
    )
    assert (out / "data" / "part-00000.parquet").is_file()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["out"]

    relative = copy.deepcopy(manifest)
    relative["files"][0]["path"] = "../escape.parquet"
    with pytest.raises(VerificationError, match="outside"):
        _fetch_with_paths(
            fixtures_dir, relative, "../escape.parquet", "membership.bin", tmp_path / "rel"
        )
    assert not (tmp_path / "escape.parquet").exists()

    absolute = copy.deepcopy(manifest)
    target = str(tmp_path / "abs.bin")
    absolute["membership_index"]["path"] = target
    with pytest.raises(VerificationError, match="outside"):
        _fetch_with_paths(
            fixtures_dir, absolute, "data/part-00000.parquet", target, tmp_path / "abs"
        )
    assert not (tmp_path / "abs.bin").exists()


def test_a_mismatch_cannot_delete_a_file_outside_the_destination(
    fixtures_dir: Path, manifest: dict, tmp_path: Path
) -> None:
    import copy

    victim = tmp_path / "victim"
    victim.write_text("dummy victim content")
    bad = copy.deepcopy(manifest)
    bad["files"][0]["path"] = "../victim"
    bad["files"][0]["sha256"] = "0" * 64
    with pytest.raises(VerificationError, match="outside"):
        _fetch_with_paths(fixtures_dir, bad, "../victim", "membership.bin", tmp_path / "out")
    assert victim.read_text() == "dummy victim content"


def test_redeem_keeps_manifest_paths_inside_the_destination(tmp_path: Path) -> None:
    import hashlib

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from padhoc.signing import sign_manifest

    content = b"key\nhash-dummy-1\n"
    rendition = {
        "spec": "padhoc-rendition/1",
        "files": [
            {
                "path": "../escape.csv",
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
            }
        ],
    }
    signature = sign_manifest(rendition, Ed25519PrivateKey.generate())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/grants/redeem"):
            return httpx.Response(
                200,
                json={
                    "delivery_id": "d1",
                    "manifest": rendition,
                    "signature": signature,
                    "public_key": signature["public_key"],
                    "fingerprint": signature["fingerprint"],
                    "files": [{"path": "../escape.csv", "url": PART}],
                },
            )
        if request.url.host == "files.test":
            return httpx.Response(200, content=content)
        return httpx.Response(404, json={"error": {"code": "not_found", "message": "no"}})

    with pytest.raises(VerificationError, match="outside"):
        _escape_client(handler).redeem_delivery_grant("grant-dummy", tmp_path / "delivery")
    assert not (tmp_path / "escape.csv").exists()
