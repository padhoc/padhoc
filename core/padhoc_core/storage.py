"""Object storage behind the S3 API.

Padhoc never overwrites an object: every ``put`` is conditional and fails when the key
exists. That is enforced here with ``If-None-Match: *`` plus a HEAD check for providers that
ignore the header, not with any provider-specific feature.

``PostgresStorage`` (``storage_postgres``) keeps files in the database for installs without a
bucket, and ``MemoryStorage`` exists for tests; both have the same contract.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import quote

from padhoc_core.config import Settings

if TYPE_CHECKING:
    from collections.abc import Iterator


class ObjectExists(Exception):
    pass


class ObjectMissing(Exception):
    pass


class Storage(Protocol):
    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...
    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def download_to(self, key: str, path: Path) -> None: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def list_keys(self, prefix: str) -> list[str]: ...
    def presign_get(
        self, key: str, expires_seconds: int, *, filename: str | None = None
    ) -> str: ...
    def size(self, key: str) -> int: ...


@dataclass(slots=True)
class S3Config:
    endpoint: str
    region: str
    bucket: str
    access_key: str
    secret_key: str
    path_style: bool = False
    public_endpoint: str | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> S3Config:
        if not (
            settings.s3_endpoint
            and settings.s3_bucket
            and settings.s3_access_key
            and settings.s3_secret_key
        ):
            raise ValueError(
                "PADHOC_S3_ENDPOINT, PADHOC_S3_BUCKET, PADHOC_S3_ACCESS_KEY and "
                "PADHOC_S3_SECRET_KEY are needed to use a bucket"
            )
        return cls(
            endpoint=settings.s3_endpoint,
            region=settings.s3_region,
            bucket=settings.s3_bucket,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key.get_secret_value(),
            path_style=settings.s3_path_style,
            public_endpoint=settings.s3_public_endpoint,
        )


def _make_client(config: S3Config, endpoint: str) -> Any:
    import boto3
    from botocore.config import Config as BotoConfig

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=config.region,
        aws_access_key_id=config.access_key,
        aws_secret_access_key=config.secret_key,
        config=BotoConfig(
            s3={"addressing_style": "path" if config.path_style else "virtual"},
            signature_version="s3v4",
            # boto3 >= 1.36 sends CRC checksums by default, which several S3-compatible
            # providers reject. "when_required" keeps the old behaviour.
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    )


class S3Storage:
    def __init__(self, config: S3Config) -> None:
        self.config = config
        self.bucket = config.bucket
        self._client = _make_client(config, config.endpoint)
        self._public_client = (
            _make_client(config, config.public_endpoint)
            if config.public_endpoint and config.public_endpoint != config.endpoint
            else self._client
        )

    # -- writes ------------------------------------------------------------------------------

    def _assert_absent(self, key: str) -> None:
        if self.exists(key):
            raise ObjectExists(key)

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        self._assert_absent(key)
        self._client.put_object(
            Bucket=self.bucket, Key=key, Body=data, ContentType=content_type, IfNoneMatch="*"
        )

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> None:
        self._assert_absent(key)
        with path.open("rb") as handle:
            self._client.put_object(
                Bucket=self.bucket, Key=key, Body=handle, ContentType=content_type, IfNoneMatch="*"
            )

    # -- reads -------------------------------------------------------------------------------

    def get_bytes(self, key: str) -> bytes:
        from botocore.exceptions import ClientError

        try:
            response = self._client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise ObjectMissing(key) from exc
            raise
        return bytes(response["Body"].read())

    def download_to(self, key: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._client.download_file(self.bucket, key, str(path))

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise
        return True

    def size(self, key: str) -> int:
        return int(self._client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self.bucket, Key=key)

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(item["Key"] for item in page.get("Contents", []))
        return keys

    def presign_get(self, key: str, expires_seconds: int, *, filename: str | None = None) -> str:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{quote(filename)}"'
        return str(
            self._public_client.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=expires_seconds
            )
        )

    def ensure_bucket(self) -> None:
        """Create the bucket if it is missing (used by the compose quickstart and tests)."""
        from botocore.exceptions import ClientError

        try:
            self._client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self.bucket)


class MemoryStorage:
    """In-process storage with the same never-overwrite contract. For tests."""

    def __init__(self) -> None:
        self._objects: dict[str, bytes] = {}
        self._lock = threading.Lock()
        self.presigned: list[str] = []

    def put_bytes(
        self, key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> None:
        with self._lock:
            if key in self._objects:
                raise ObjectExists(key)
            self._objects[key] = bytes(data)

    def put_file(
        self, key: str, path: Path, content_type: str = "application/octet-stream"
    ) -> None:
        self.put_bytes(key, path.read_bytes(), content_type)

    def get_bytes(self, key: str) -> bytes:
        try:
            return self._objects[key]
        except KeyError as exc:
            raise ObjectMissing(key) from exc

    def download_to(self, key: str, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.get_bytes(key))

    def exists(self, key: str) -> bool:
        return key in self._objects

    def size(self, key: str) -> int:
        return len(self.get_bytes(key))

    def delete(self, key: str) -> None:
        self._objects.pop(key, None)

    def list_keys(self, prefix: str) -> list[str]:
        return sorted(k for k in self._objects if k.startswith(prefix))

    def presign_get(self, key: str, expires_seconds: int, *, filename: str | None = None) -> str:
        url = f"memory://{key}?expires={expires_seconds}"
        self.presigned.append(url)
        return url

    def keys(self) -> Iterator[str]:
        return iter(sorted(self._objects))


# --- key layout -------------------------------------------------------------------------------


def snapshot_prefix(workspace_id: str, snapshot_id: str) -> str:
    return f"ws/{workspace_id}/snapshots/{snapshot_id}/"


def delivery_prefix(workspace_id: str, delivery_id: str) -> str:
    return f"ws/{workspace_id}/deliveries/{delivery_id}/"


def make_storage(settings: Settings, kind: str | None = None) -> Storage:
    """The store ``PADHOC_STORAGE`` names, or ``kind`` when given."""
    if (kind or settings.storage) == "postgres":
        from padhoc_core.storage_postgres import PostgresStorage, url_signing_key

        return PostgresStorage(
            settings.psycopg_url,
            base_url=settings.base_url,
            signing_key=url_signing_key(settings.master_key_bytes),
        )
    return S3Storage(S3Config.from_settings(settings))


def copy_all(source: Storage, target: Storage, prefix: str = "") -> tuple[int, int]:
    """Copy every file the target lacks, e.g. from the database to a bucket. Returns
    (copied, already there); files already at the target are never overwritten."""
    copied = present = 0
    for key in source.list_keys(prefix):
        if target.exists(key):
            present += 1
            continue
        target.put_bytes(key, source.get_bytes(key), _CONTENT_TYPES.get(Path(key).suffix, _BINARY))
        copied += 1
    return copied, present


_BINARY = "application/octet-stream"
_CONTENT_TYPES = {
    ".csv": "text/csv",
    ".json": "application/json",
    ".parquet": "application/vnd.apache.parquet",
}


_storage_singleton: Storage | None = None


def get_storage() -> Storage:
    global _storage_singleton  # noqa: PLW0603 - process-wide client cache
    if _storage_singleton is None:
        from padhoc_core.config import get_settings

        _storage_singleton = make_storage(get_settings())
    return _storage_singleton


def set_storage(storage: Storage | None) -> None:
    global _storage_singleton  # noqa: PLW0603
    _storage_singleton = storage
