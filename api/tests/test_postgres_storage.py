"""Files in the database (PADHOC_STORAGE=postgres, ADR 0014): the storage contract, and the
signed links the API serves in place of presigned S3 URLs."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from padhoc_core.config import get_settings
from padhoc_core.storage import ObjectExists, ObjectMissing
from padhoc_core.storage_postgres import PostgresStorage, url_signing_key

from .conftest import World


@pytest.fixture
def storage(databases: dict[str, str]) -> Iterator[PostgresStorage]:
    settings = get_settings()
    store = PostgresStorage(
        databases["metadata"],
        base_url="http://test",
        signing_key=url_signing_key(settings.master_key_bytes),
    )
    for key in store.list_keys("tests/"):
        store.delete(key)
    yield store
    store.close()


def test_the_contract_matches_the_bucket(storage: PostgresStorage, tmp_path: Path) -> None:
    storage.put_bytes("tests/a/one.csv", b"x,y\n1,2\n", "text/csv")
    with pytest.raises(ObjectExists):
        storage.put_bytes("tests/a/one.csv", b"changed")
    assert storage.get_bytes("tests/a/one.csv") == b"x,y\n1,2\n"
    assert storage.exists("tests/a/one.csv") and not storage.exists("tests/a/none")
    assert storage.stat("tests/a/one.csv") == (8, "text/csv")
    with pytest.raises(ObjectMissing):
        storage.get_bytes("tests/a/none")
    with pytest.raises(ObjectMissing):
        storage.size("tests/a/none")

    part = tmp_path / "part.parquet"
    part.write_bytes(bytes(range(256)) * 9)
    storage.put_file("tests/a/part.parquet", part, "application/vnd.apache.parquet")
    # A prefix that is a LIKE pattern must not match more than itself.
    storage.put_bytes("tests/a_b/other", b"1")
    assert storage.list_keys("tests/a/") == ["tests/a/one.csv", "tests/a/part.parquet"]

    assert b"".join(storage.iter_chunks("tests/a/part.parquet", chunk_bytes=1000)) == (
        part.read_bytes()
    )
    storage.download_to("tests/a/part.parquet", tmp_path / "out" / "part.parquet")
    assert (tmp_path / "out" / "part.parquet").read_bytes() == part.read_bytes()

    storage.delete("tests/a/one.csv")
    storage.delete("tests/a/one.csv")
    assert not storage.exists("tests/a/one.csv")


async def test_a_signed_link_serves_exactly_one_file(
    world: World, storage: PostgresStorage
) -> None:
    storage.put_bytes("tests/link/data.csv", b"email\na@example.org\n", "text/csv")
    url = storage.presign_get("tests/link/data.csv", 60, filename="list.csv")
    parts = urlsplit(url)
    assert url.startswith("http://test/api/v1/files/tests/link/data.csv?")
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}

    previous = world.app.state.storage
    world.app.state.storage = storage
    try:
        response = await world.client.get(parts.path, params=query)
        assert response.status_code == 200
        assert response.content == b"email\na@example.org\n"
        assert response.headers["content-type"].startswith("text/csv")
        assert response.headers["content-disposition"] == 'attachment; filename="list.csv"'
        assert response.headers["cache-control"] == "private, no-store"

        tampered = {**query, "signature": query["signature"][:-2] + "AA"}
        assert (await world.client.get(parts.path, params=tampered)).status_code == 403
        renamed = {**query, "filename": "other.csv"}
        assert (await world.client.get(parts.path, params=renamed)).status_code == 403
        other_file = parts.path.replace("data.csv", "secret.csv")
        assert (await world.client.get(other_file, params=query)).status_code == 403
        expired = {**query, "expires": "1000"}
        assert (await world.client.get(parts.path, params=expired)).status_code == 403

        storage.delete("tests/link/data.csv")
        assert (await world.client.get(parts.path, params=query)).status_code == 404
    finally:
        world.app.state.storage = previous

    # With a bucket, links point at the bucket: the route knows no files.
    assert (await world.client.get(parts.path, params=query)).status_code == 404
