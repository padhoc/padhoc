"""Sealpod SDK: verify and fetch sealed snapshots.

The modules under ``sealpod.spec``-style names (``canonical``, ``signing``, ``keys``,
``membership``) are the reference implementation of the open snapshot spec in ``spec/``.
They have no dependency on the Sealpod server and are licensed under Apache-2.0.
"""

from sealpod.canonical import canonical_json, fingerprint
from sealpod.client import Client, FetchedSnapshot
from sealpod.errors import SealpodError, VerificationError
from sealpod.keys import KeyType, normalize_key
from sealpod.membership import MembershipIndex, membership_hmac
from sealpod.signing import sign_manifest, verify_signature
from sealpod.verify import VerificationResult, verify_snapshot_dir

__all__ = [
    "Client",
    "FetchedSnapshot",
    "KeyType",
    "MembershipIndex",
    "SealpodError",
    "VerificationError",
    "VerificationResult",
    "canonical_json",
    "fingerprint",
    "membership_hmac",
    "normalize_key",
    "sign_manifest",
    "verify_signature",
    "verify_snapshot_dir",
]

__version__ = "0.1.0"
