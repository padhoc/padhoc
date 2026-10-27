"""Membership index (spec/membership-index.md).

``membership.bin`` is the concatenation of the sorted, de-duplicated HMAC-SHA256 digests of
every normalized key in the snapshot. 32 bytes per entry, no header. Because the HMAC key
is a per-workspace secret, the file reveals nothing on its own, yet the workspace can
answer "was this key in snapshot N?" long after the Parquet files are gone.
"""

from __future__ import annotations

import bisect
import hashlib
import hmac
from collections.abc import Iterable, Iterator
from pathlib import Path

ENTRY_SIZE = 32
ALGORITHM = "hmac-sha256"


def membership_hmac(secret: bytes, normalized_key: str) -> bytes:
    return hmac.new(secret, normalized_key.encode("utf-8"), hashlib.sha256).digest()


class MembershipIndex:
    """An in-memory, sorted list of 32-byte digests with binary search."""

    __slots__ = ("_entries",)

    def __init__(self, entries: list[bytes]) -> None:
        self._entries = entries

    @classmethod
    def build(cls, digests: Iterable[bytes]) -> MembershipIndex:
        return cls(sorted(set(digests)))

    @classmethod
    def from_bytes(cls, data: bytes) -> MembershipIndex:
        if len(data) % ENTRY_SIZE:
            raise ValueError("membership index length is not a multiple of 32 bytes")
        entries = [data[i : i + ENTRY_SIZE] for i in range(0, len(data), ENTRY_SIZE)]
        for i in range(1, len(entries)):
            if entries[i - 1] >= entries[i]:
                raise ValueError("membership index is not sorted and unique")
        return cls(entries)

    @classmethod
    def from_path(cls, path: str | Path) -> MembershipIndex:
        return cls.from_bytes(Path(path).read_bytes())

    def to_bytes(self) -> bytes:
        return b"".join(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __iter__(self) -> Iterator[bytes]:
        return iter(self._entries)

    def __contains__(self, digest: object) -> bool:
        if not isinstance(digest, bytes | bytearray):
            return False
        i = bisect.bisect_left(self._entries, bytes(digest))
        return i < len(self._entries) and self._entries[i] == digest

    def contains_key(self, secret: bytes, normalized_key: str) -> bool:
        return membership_hmac(secret, normalized_key) in self

    def diff(self, other: MembershipIndex) -> tuple[int, int]:
        """Return ``(added, removed)`` counts of ``self`` relative to ``other`` (the parent)."""
        a, b = self._entries, other._entries
        i = j = added = removed = 0
        while i < len(a) and j < len(b):
            if a[i] == b[j]:
                i += 1
                j += 1
            elif a[i] < b[j]:
                added += 1
                i += 1
            else:
                removed += 1
                j += 1
        added += len(a) - i
        removed += len(b) - j
        return added, removed
