"""The Python SDK against the cross-language fixtures in spec/fixtures/v1."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sealpod import (
    MembershipIndex,
    VerificationError,
    canonical_json,
    fingerprint,
    membership_hmac,
    normalize_key,
    sign_manifest,
    verify_signature,
    verify_snapshot_dir,
)
from sealpod.cli import main as cli_main
from sealpod.keys import mask_key, mask_value


def test_canonical_vectors(vectors: dict) -> None:
    for vector in vectors["canonical_json"]:
        assert canonical_json(vector["input"]).decode("utf-8") == vector["canonical"]


def test_canonical_matches_fixture_bytes(fixtures_dir: Path, manifest: dict) -> None:
    assert canonical_json(manifest) == (fixtures_dir / "canonical.bin").read_bytes()


def test_canonical_rejects_floats() -> None:
    with pytest.raises(ValueError, match="floats"):
        canonical_json({"a": 1.5})


def test_fingerprint_vector(vectors: dict, manifest: dict) -> None:
    assert fingerprint(manifest) == vectors["fingerprint"]["expected"]


def test_signature_verifies(manifest: dict, signature: dict, public_key: str) -> None:
    assert verify_signature(manifest, signature) == signature["fingerprint"]
    assert verify_signature(manifest, signature, public_key=public_key) == signature["fingerprint"]


def test_tampered_manifest_rejected(fixtures_dir: Path, signature: dict) -> None:
    tampered = json.loads((fixtures_dir / "manifest.tampered.json").read_text("utf-8"))
    with pytest.raises(VerificationError, match="fingerprint mismatch"):
        verify_signature(tampered, signature)


def test_wrong_pinned_key_rejected(manifest: dict, signature: dict) -> None:
    other = sign_manifest(manifest, Ed25519PrivateKey.generate())
    with pytest.raises(VerificationError, match="pinned"):
        verify_signature(manifest, signature, public_key=other["public_key"])


def test_corrupted_signature_rejected(manifest: dict, signature: dict) -> None:
    corrupted = dict(signature, signature="AAAA" + signature["signature"][4:])
    with pytest.raises(VerificationError, match="invalid"):
        verify_signature(manifest, corrupted)


def test_sign_roundtrip() -> None:
    key = Ed25519PrivateKey.generate()
    doc = sign_manifest({"a": 1, "b": "ü"}, key)
    assert doc["algorithm"] == "ed25519"
    assert verify_signature({"b": "ü", "a": 1}, doc) == doc["fingerprint"]


def test_membership_vectors(fixtures_dir: Path, vectors: dict) -> None:
    secret = bytes.fromhex(vectors["membership_hmac"]["secret_hex"])
    index = MembershipIndex.from_path(fixtures_dir / "membership.bin")
    assert len(index) == len(vectors["membership_hmac"]["entries"])
    for entry in vectors["membership_hmac"]["entries"]:
        assert membership_hmac(secret, entry["key"]).hex() == entry["hmac_hex"]
        assert index.contains_key(secret, entry["key"])
    missing = vectors["membership_hmac"]["not_member"]
    assert bytes.fromhex(missing["hmac_hex"]) not in index
    assert "not bytes" not in index


def test_membership_diff(fixtures_dir: Path) -> None:
    index = MembershipIndex.from_path(fixtures_dir / "membership.bin")
    entries = list(index)
    smaller = MembershipIndex(entries[1:])
    assert smaller.diff(index) == (0, 1)
    assert index.diff(smaller) == (1, 0)
    assert index.diff(index) == (0, 0)


def test_membership_rejects_unsorted() -> None:
    a, b = b"\x02" * 32, b"\x01" * 32
    with pytest.raises(ValueError, match="sorted"):
        MembershipIndex.from_bytes(a + b)
    with pytest.raises(ValueError, match="multiple"):
        MembershipIndex.from_bytes(b"\x00" * 33)


def test_key_normalization_vectors(vectors: dict) -> None:
    for vector in vectors["key_normalization"]:
        result = normalize_key(
            vector["input"], vector["type"], default_country=vector.get("default_country")
        )
        assert (result.value, result.valid) == (vector["normalized"], vector["valid"]), vector


def test_masking() -> None:
    assert mask_key("john@gmail.com", "email") == "j***@gmail.com"
    assert mask_key("+31612345678", "phone") == "+3161*****78"
    assert mask_key("abcdef", "id") == "ab***"
    assert mask_key(None, "id") == "∅"
    assert mask_value("Sanne") == "S***"
    assert mask_value(None) == "∅"


def test_verify_snapshot_dir(fixtures_dir: Path, public_key: str) -> None:
    result = verify_snapshot_dir(fixtures_dir, public_key=public_key)
    assert result.ok and result.rows == 4 and result.membership_checked
    assert result.files_checked == ["data/part-00000.parquet"]


def test_verify_detects_modified_data(fixtures_dir: Path, tmp_path: Path) -> None:
    copy = tmp_path / "snap"
    shutil.copytree(fixtures_dir, copy)
    part = copy / "data" / "part-00000.parquet"
    data = bytearray(part.read_bytes())
    data[-1] ^= 0xFF
    part.write_bytes(bytes(data))
    with pytest.raises(VerificationError, match="hash mismatch"):
        verify_snapshot_dir(copy)


def test_verify_expired_snapshot(fixtures_dir: Path, tmp_path: Path) -> None:
    copy = tmp_path / "snap"
    shutil.copytree(fixtures_dir, copy)
    shutil.rmtree(copy / "data")
    with pytest.raises(VerificationError, match="missing data file"):
        verify_snapshot_dir(copy)
    result = verify_snapshot_dir(copy, require_data=False)
    assert result.ok and result.files_checked == [] and result.membership_checked


def test_cli_verify(
    fixtures_dir: Path, public_key: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli_main(["verify", str(fixtures_dir), "--public-key", public_key, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["rows"] == 4
    assert cli_main(["verify", str(fixtures_dir), "--public-key", "bm90IGEga2V5"]) == 1
