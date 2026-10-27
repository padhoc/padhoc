"""Ed25519 manifest signatures (spec/signature.md)."""

from __future__ import annotations

import base64
import hashlib
from typing import Any, TypedDict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from sealpod.canonical import canonical_json, fingerprint
from sealpod.errors import VerificationError

SIGNATURE_VERSION = "1.0"
ALGORITHM = "ed25519"


class SignatureDocument(TypedDict):
    sealpod_signature_version: str
    algorithm: str
    key_id: str
    public_key: str
    fingerprint: str
    signature: str


def key_id_for(public_key_raw: bytes) -> str:
    """Short stable identifier of a public key: first 16 hex chars of its SHA-256."""
    return hashlib.sha256(public_key_raw).hexdigest()[:16]


def encode_public_key(public_key: Ed25519PublicKey) -> str:
    from cryptography.hazmat.primitives import serialization

    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


def decode_public_key(encoded: str) -> Ed25519PublicKey:
    try:
        raw = base64.b64decode(encoded, validate=True)
        return Ed25519PublicKey.from_public_bytes(raw)
    except Exception as exc:
        raise VerificationError(f"invalid public key: {exc}") from exc


def sign_manifest(manifest: Any, private_key: Ed25519PrivateKey) -> SignatureDocument:
    """Sign the canonical form of ``manifest`` and return the signature document."""
    payload = canonical_json(manifest)
    signature = private_key.sign(payload)
    public_key = private_key.public_key()
    from cryptography.hazmat.primitives import serialization

    raw_pub = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {
        "sealpod_signature_version": SIGNATURE_VERSION,
        "algorithm": ALGORITHM,
        "key_id": key_id_for(raw_pub),
        "public_key": base64.b64encode(raw_pub).decode("ascii"),
        "fingerprint": fingerprint(manifest),
        "signature": base64.b64encode(signature).decode("ascii"),
    }


def verify_signature(
    manifest: Any,
    signature_doc: dict[str, Any],
    *,
    public_key: str | None = None,
) -> str:
    """Verify ``signature_doc`` against ``manifest``.

    ``public_key`` (base64, raw 32 bytes) pins the workspace key the caller trusts. When it
    is omitted the key embedded in the document is used, which proves integrity but not
    origin; callers who care about origin should always pin.

    Returns the fingerprint on success and raises ``VerificationError`` otherwise.
    """
    if signature_doc.get("algorithm") != ALGORITHM:
        raise VerificationError(
            f"unsupported signature algorithm: {signature_doc.get('algorithm')!r}"
        )
    embedded = signature_doc.get("public_key")
    if not isinstance(embedded, str):
        raise VerificationError("signature document has no public key")
    if public_key is not None and public_key != embedded:
        raise VerificationError("signature public key does not match the pinned workspace key")

    expected_fp = fingerprint(manifest)
    if signature_doc.get("fingerprint") != expected_fp:
        raise VerificationError(
            f"fingerprint mismatch: manifest is {expected_fp}, signature says {signature_doc.get('fingerprint')}"
        )
    key = decode_public_key(embedded)
    try:
        sig = base64.b64decode(str(signature_doc.get("signature", "")), validate=True)
        key.verify(sig, canonical_json(manifest))
    except (InvalidSignature, ValueError) as exc:
        raise VerificationError("manifest signature is invalid") from exc
    return expected_fp
