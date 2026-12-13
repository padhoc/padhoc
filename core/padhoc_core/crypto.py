"""Keys and secrets.

* A single **master key** lives in the environment and never in the database.
* Each workspace owns three keys, generated on creation and stored encrypted under the master
  key: an HMAC key for the membership index, an Ed25519 key for signing manifests and a data
  encryption key (DEK) for the credentials of its sources, destinations and channels.
* Destroying a workspace's HMAC key makes every membership index meaningless
  ("crypto-shredding"); see docs/threat-model.md.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cache

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ENVELOPE_VERSION = b"v1"
_NONCE_SIZE = 12


# --- symmetric envelopes -----------------------------------------------------------------


def encrypt(key: bytes, plaintext: bytes, aad: str) -> str:
    """AES-256-GCM. Returns ``v1.<base64(nonce||ciphertext)>``; ``aad`` binds the context."""
    nonce = secrets.token_bytes(_NONCE_SIZE)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, aad.encode("utf-8"))
    return ENVELOPE_VERSION.decode() + "." + base64.b64encode(nonce + ciphertext).decode("ascii")


def decrypt(key: bytes, envelope: str, aad: str) -> bytes:
    version, _, payload = envelope.partition(".")
    if version.encode() != ENVELOPE_VERSION:
        raise ValueError(f"unknown envelope version {version!r}")
    raw = base64.b64decode(payload, validate=True)
    nonce, ciphertext = raw[:_NONCE_SIZE], raw[_NONCE_SIZE:]
    return AESGCM(key).decrypt(nonce, ciphertext, aad.encode("utf-8"))


# --- workspace keyring -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WorkspaceKeyring:
    workspace_id: str
    hmac_key: bytes
    signing_key: Ed25519PrivateKey
    dek: bytes

    @property
    def public_key_b64(self) -> str:
        raw = self.signing_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        return base64.b64encode(raw).decode("ascii")

    def membership_hmac(self, normalized_key: str) -> bytes:
        return hmac.new(self.hmac_key, normalized_key.encode("utf-8"), hashlib.sha256).digest()

    def encrypt_secret(self, plaintext: str | bytes, aad: str) -> str:
        data = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
        return encrypt(self.dek, data, f"ws:{self.workspace_id}:{aad}")

    def decrypt_secret(self, envelope: str, aad: str) -> bytes:
        return decrypt(self.dek, envelope, f"ws:{self.workspace_id}:{aad}")


@dataclass(frozen=True, slots=True)
class EncryptedWorkspaceKeys:
    hmac_key_enc: str
    signing_key_enc: str
    signing_public_key: str
    dek_enc: str


def generate_workspace_keys(master_key: bytes, workspace_id: str) -> EncryptedWorkspaceKeys:
    hmac_key = secrets.token_bytes(32)
    dek = secrets.token_bytes(32)
    signing_key = Ed25519PrivateKey.generate()
    private_raw = signing_key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()
    )
    public_raw = signing_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return EncryptedWorkspaceKeys(
        hmac_key_enc=encrypt(master_key, hmac_key, f"ws:{workspace_id}:hmac"),
        signing_key_enc=encrypt(master_key, private_raw, f"ws:{workspace_id}:signing"),
        signing_public_key=base64.b64encode(public_raw).decode("ascii"),
        dek_enc=encrypt(master_key, dek, f"ws:{workspace_id}:dek"),
    )


def open_workspace_keys(
    master_key: bytes, workspace_id: str, keys: EncryptedWorkspaceKeys
) -> WorkspaceKeyring:
    private_raw = decrypt(master_key, keys.signing_key_enc, f"ws:{workspace_id}:signing")
    return WorkspaceKeyring(
        workspace_id=workspace_id,
        hmac_key=decrypt(master_key, keys.hmac_key_enc, f"ws:{workspace_id}:hmac"),
        signing_key=Ed25519PrivateKey.from_private_bytes(private_raw),
        dek=decrypt(master_key, keys.dek_enc, f"ws:{workspace_id}:dek"),
    )


# --- tokens and passwords ----------------------------------------------------------------

_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def random_string(length: int = 32) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def generate_api_token(kind: str) -> tuple[str, str, str]:
    """Return ``(token, sha256_hex, display_prefix)``. The token itself is shown once."""
    token = f"ph_{kind}_{random_string(40)}"
    return token, hash_token(token), token[: len(f"ph_{kind}_") + 6]


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_opaque_token(length: int = 48) -> tuple[str, str]:
    token = secrets.token_urlsafe(length)
    return token, hash_token(token)


def generate_master_key() -> str:
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")


_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


# Argon2id with the library's defaults takes 64 MiB and tens of milliseconds a call. In a request
# it runs here: off the event loop, which would otherwise serve nothing else meanwhile, and at
# most two at a time, so a burst of attempts queues instead of taking a thread and 64 MiB each.
_PASSWORD_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="padhoc-argon2")


@cache
def _stand_in_hash() -> str:
    """A hash of nothing anyone knows, with the same parameters as real ones."""
    return _hasher.hash(secrets.token_urlsafe(32))


async def hash_password_async(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_PASSWORD_POOL, hash_password, password)


async def verify_password_async(password_hash: str | None, password: str) -> bool:
    """``verify_password`` off the event loop. Without a hash (no such account, or one without
    a password) it checks a stand-in that never matches, so every attempt costs the same and
    the time taken does not tell which addresses have an account."""
    if password_hash is None:
        loop = asyncio.get_running_loop()
        stand_in = await loop.run_in_executor(_PASSWORD_POOL, _stand_in_hash)
        await loop.run_in_executor(_PASSWORD_POOL, verify_password, stand_in, password)
        return False
    return await asyncio.get_running_loop().run_in_executor(
        _PASSWORD_POOL, verify_password, password_hash, password
    )


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
