from __future__ import annotations

import os
from pathlib import Path

import pytest

from padhoc_core.storage import (
    MemoryStorage,
    ObjectExists,
    ObjectMissing,
    S3Config,
    S3Storage,
    copy_all,
    snapshot_prefix,
)


def test_memory_storage_contract(tmp_path: Path) -> None:
    storage = MemoryStorage()
    storage.put_bytes("a/b", b"1")
    with pytest.raises(ObjectExists):
        storage.put_bytes("a/b", b"2")
    assert storage.get_bytes("a/b") == b"1" and storage.exists("a/b") and storage.size("a/b") == 1
    with pytest.raises(ObjectMissing):
        storage.get_bytes("missing")
    file = tmp_path / "f.bin"
    file.write_bytes(b"xyz")
    storage.put_file("a/c", file)
    assert storage.list_keys("a/") == ["a/b", "a/c"]
    storage.download_to("a/c", tmp_path / "out" / "f.bin")
    assert (tmp_path / "out" / "f.bin").read_bytes() == b"xyz"
    assert storage.presign_get("a/c", 60).startswith("memory://a/c")
    storage.delete("a/b")
    assert not storage.exists("a/b")


def test_key_layout() -> None:
    assert snapshot_prefix("ws", "snap") == "ws/ws/snapshots/snap/"


@pytest.mark.s3
def test_s3_storage_never_overwrites(tmp_path: Path) -> None:
    endpoint = os.environ.get("PADHOC_TEST_S3_ENDPOINT")
    if not endpoint:
        pytest.skip("PADHOC_TEST_S3_ENDPOINT not set")
    storage = S3Storage(
        S3Config(
            endpoint=endpoint,
            region="us-east-1",
            bucket="padhoc-test",
            access_key=os.environ.get("PADHOC_TEST_S3_ACCESS_KEY", "padhoc"),
            secret_key=os.environ.get("PADHOC_TEST_S3_SECRET_KEY", "padhoc-secret"),
            path_style=True,
        )
    )
    storage.ensure_bucket()
    key = "tests/never-overwrite"
    storage.delete(key)
    storage.put_bytes(key, b"one")
    with pytest.raises(ObjectExists):
        storage.put_bytes(key, b"two")
    assert storage.get_bytes(key) == b"one"
    assert "tests/never-overwrite" in storage.list_keys("tests/")
    assert storage.presign_get(key, 60).startswith("http")
    storage.delete(key)


def test_copy_all_fills_in_what_the_target_lacks() -> None:
    source, target = MemoryStorage(), MemoryStorage()
    source.put_bytes("ws/1/a/data/part-0.parquet", b"p")
    source.put_bytes("ws/1/a/manifest.json", b"{}")
    source.put_bytes("ws/2/b/data.csv", b"c")
    target.put_bytes("ws/1/a/manifest.json", b"{}")
    assert copy_all(source, target) == (2, 1)
    assert target.list_keys("") == source.list_keys("")
    assert copy_all(source, target) == (0, 3)
