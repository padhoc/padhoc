"""Files in the metadata database, for installs without a bucket (``PADHOC_STORAGE=postgres``,
ADR 0014).

Same contract as the S3 store: a key is written once (``INSERT ... ON CONFLICT DO NOTHING``)
and never updated. What a presigned S3 URL does, the API does here: ``presign_get`` returns a
link to ``/api/v1/files/...`` that expires and is signed with a key derived from the master
key, and the files router checks that signature before it streams the bytes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import quote, urlencode

from psycopg_pool import ConnectionPool

from padhoc_core.storage import ObjectExists, ObjectMissing

FILES_PATH = "/api/v1/files/"
CHUNK_BYTES = 1024 * 1024


def url_signing_key(master_key: bytes) -> bytes:
    """A key used for file links only, derived so a link never says anything about the master key."""
    return hmac.new(master_key, b"padhoc:file-links:v1", hashlib.sha256).digest()


def _signature(signing_key: bytes, key: str, expires: int, filename: str) -> str:
    message = f"{key}\n{expires}\n{filename}".encode()
    digest = hmac.new(signing_key, message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class PostgresStorage:
    def __init__(
        self, conninfo: str, *, base_url: str, signing_key: bytes, pool_size: int = 3
    ) -> None:
        # Idle, the pool holds no connection: small managed databases have few to spare.
        self._pool = ConnectionPool(
            conninfo, min_size=0, max_size=pool_size, open=True, name="padhoc-files"
        )
        self._base_url = base_url.rstrip("/")
        self._signing_key = signing_key

    def close(self) -> None:
        self._pool.close()

    # -- writes ------------------------------------------------------------------------------

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        with self._pool.connection() as connection:
            cursor = connection.execute(
                "INSERT INTO stored_files (key, content_type, size, data) VALUES (%s, %s, %s, %s)"
                " ON CONFLICT (key) DO NOTHING",
                (key, content_type, len(data), data),
            )
            if cursor.rowcount == 0:
                raise ObjectExists(key)

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> None:
        self.put_bytes(key, path.read_bytes(), content_type)

    def delete(self, key: str) -> None:
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM stored_files WHERE key = %s", (key,))

    # -- reads -------------------------------------------------------------------------------

    def get_bytes(self, key: str) -> bytes:
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT data FROM stored_files WHERE key = %s", (key,)
            ).fetchone()
        if row is None:
            raise ObjectMissing(key)
        return bytes(row[0])

    def download_to(self, key: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            for chunk in self.iter_chunks(key):
                handle.write(chunk)

    def exists(self, key: str) -> bool:
        with self._pool.connection() as connection:
            row = connection.execute("SELECT 1 FROM stored_files WHERE key = %s", (key,)).fetchone()
        return row is not None

    def stat(self, key: str) -> tuple[int, str]:
        """Size in bytes and content type."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT size, content_type FROM stored_files WHERE key = %s", (key,)
            ).fetchone()
        if row is None:
            raise ObjectMissing(key)
        return int(row[0]), str(row[1])

    def size(self, key: str) -> int:
        return self.stat(key)[0]

    def list_keys(self, prefix: str) -> list[str]:
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT key FROM stored_files WHERE starts_with(key, %s) ORDER BY key", (prefix,)
            ).fetchall()
        return [str(row[0]) for row in rows]

    def iter_chunks(self, key: str, chunk_bytes: int = CHUNK_BYTES) -> Iterator[bytes]:
        """The file in slices, so a download never holds a whole Parquet part in memory."""
        size = self.size(key)
        offset = 0
        while offset < size:
            with self._pool.connection() as connection:
                row = connection.execute(
                    "SELECT substring(data FROM %s FOR %s) FROM stored_files WHERE key = %s",
                    (offset + 1, chunk_bytes, key),
                ).fetchone()
            if row is None:
                raise ObjectMissing(key)
            yield bytes(row[0])
            offset += chunk_bytes

    # -- links -------------------------------------------------------------------------------

    def presign_get(self, key: str, expires_seconds: int, *, filename: str | None = None) -> str:
        expires = int(time.time()) + expires_seconds
        params = {"expires": str(expires)}
        if filename:
            params["filename"] = filename
        params["signature"] = _signature(self._signing_key, key, expires, filename or "")
        return f"{self._base_url}{FILES_PATH}{quote(key)}?{urlencode(params)}"

    def link_is_valid(self, key: str, expires: int, filename: str | None, signature: str) -> bool:
        if expires < time.time():
            return False
        expected = _signature(self._signing_key, key, expires, filename or "")
        return hmac.compare_digest(expected, signature)
