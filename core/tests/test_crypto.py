from __future__ import annotations

import base64

import pytest
from cryptography.exceptions import InvalidTag

from sealpod_core import crypto
from sealpod_core.crypto import WorkspaceKeyring

MASTER = bytes(range(32))


def test_envelope_roundtrip_and_aad() -> None:
    envelope = crypto.encrypt(MASTER, b"secret", "ctx")
    assert envelope.startswith("v1.")
    assert crypto.decrypt(MASTER, envelope, "ctx") == b"secret"
    with pytest.raises(InvalidTag):
        crypto.decrypt(MASTER, envelope, "other-context")
    with pytest.raises(InvalidTag):
        crypto.decrypt(bytes(32), envelope, "ctx")
    with pytest.raises(ValueError, match="envelope version"):
        crypto.decrypt(MASTER, "v9.abc", "ctx")


def test_workspace_keys(keyring: WorkspaceKeyring) -> None:
    assert len(keyring.hmac_key) == 32 and len(keyring.dek) == 32
    assert len(base64.b64decode(keyring.public_key_b64)) == 32
    digest = keyring.membership_hmac("ada@example.org")
    assert len(digest) == 32 and digest == keyring.membership_hmac("ada@example.org")
    assert digest != keyring.membership_hmac("Ada@example.org")
    envelope = keyring.encrypt_secret("hunter2", "source:1")
    assert keyring.decrypt_secret(envelope, "source:1") == b"hunter2"
    with pytest.raises(InvalidTag):
        keyring.decrypt_secret(envelope, "source:2")


def test_keys_are_unique_per_workspace() -> None:
    a = crypto.generate_workspace_keys(MASTER, "ws-a")
    b = crypto.generate_workspace_keys(MASTER, "ws-b")
    assert a.signing_public_key != b.signing_public_key
    with pytest.raises(InvalidTag):
        crypto.open_workspace_keys(MASTER, "ws-b", a)


def test_tokens() -> None:
    token, digest, prefix = crypto.generate_api_token("agent")
    assert token.startswith("sp_agent_") and len(token) > 40
    assert digest == crypto.hash_token(token) and len(digest) == 64
    assert token.startswith(prefix)
    other, _ = crypto.generate_opaque_token()
    assert other != token


def test_passwords() -> None:
    digest = crypto.hash_password("correct horse battery")
    assert crypto.verify_password(digest, "correct horse battery")
    assert not crypto.verify_password(digest, "wrong")
    assert not crypto.verify_password("garbage", "x")


def test_master_key_generation() -> None:
    key = crypto.generate_master_key()
    assert len(base64.b64decode(key)) == 32
