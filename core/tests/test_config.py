"""Settings that a one-click deploy gets wrong first: the master key and where files go."""

from __future__ import annotations

import base64

import pytest
from pydantic import ValidationError

from padhoc_core.config import Settings

KEY = base64.b64encode(bytes(range(32))).decode()
S3_VARS = ("PADHOC_S3_ENDPOINT", "PADHOC_S3_BUCKET", "PADHOC_S3_ACCESS_KEY", "PADHOC_S3_SECRET_KEY")


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*S3_VARS, "PADHOC_STORAGE", "PADHOC_MASTER_KEY", "PADHOC_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def settings(**values: object) -> Settings:
    return Settings(_env_file=None, database_url="postgresql://u:p@h/db", **values)  # type: ignore[call-arg]


def test_postgres_storage_needs_no_bucket() -> None:
    loaded = settings(master_key=KEY, storage="postgres")
    assert loaded.storage == "postgres" and loaded.s3_bucket is None


def test_a_missing_bucket_names_the_alternative() -> None:
    with pytest.raises(ValidationError) as caught:
        settings(master_key=KEY, s3_endpoint="https://s3.example.com")
    message = str(caught.value)
    assert "PADHOC_S3_BUCKET" in message and "PADHOC_STORAGE=postgres" in message
    assert "PADHOC_S3_ENDPOINT" not in message.split("must be set", maxsplit=1)[0]


@pytest.mark.parametrize(
    ("key", "problem"),
    [("", "is empty"), ("not base64!", "is not base64"), ("c2hvcnQ=", "exactly 32 bytes")],
)
def test_a_bad_master_key_fails_at_start(key: str, problem: str) -> None:
    with pytest.raises(ValidationError) as caught:
        settings(master_key=key, storage="postgres")
    assert problem in str(caught.value) and "padhoc-server keygen" in str(caught.value)


def test_a_good_master_key_is_kept() -> None:
    assert settings(master_key=f" {KEY}\n", storage="postgres").master_key_bytes == bytes(range(32))
