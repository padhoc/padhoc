"""Padhoc SDK: verify and fetch sealed snapshots.

The modules under ``padhoc.spec``-style names (``canonical``, ``signing``, ``keys``,
``membership``) are the reference implementation of the open snapshot spec in ``spec/``.
They have no dependency on the Padhoc server and are licensed under Apache-2.0.
"""

from padhoc.canonical import canonical_json, fingerprint
from padhoc.client import Client, FetchedSnapshot, RedeemedDelivery
from padhoc.errors import PadhocError, VerificationError
from padhoc.keys import KeyType, normalize_key
from padhoc.membership import MembershipIndex, membership_hmac
from padhoc.signing import sign_manifest, verify_signature
from padhoc.verify import VerificationResult, verify_snapshot_dir

__all__ = [
    "Client",
    "FetchedSnapshot",
    "KeyType",
    "MembershipIndex",
    "PadhocError",
    "RedeemedDelivery",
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
