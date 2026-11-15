"""Signed file links for installs that keep files in the database (ADR 0014).

The counterpart of a presigned S3 URL: no login, the link itself is the credential, it expires,
and it names one file. With a bucket, links point at the bucket and this route answers 404.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from padhoc_api.deps import StorageDep
from padhoc_core.errors import Forbidden, NotFound
from padhoc_core.storage import ObjectMissing
from padhoc_core.storage_postgres import PostgresStorage

router = APIRouter(tags=["files"])


@router.get("/files/{key:path}", include_in_schema=False)
def fetch_file(
    key: str,
    expires: int,
    signature: str,
    storage: StorageDep,
    filename: str | None = None,
) -> StreamingResponse:
    if not isinstance(storage, PostgresStorage):
        raise NotFound("no such file")
    if not storage.link_is_valid(key, expires, filename, signature):
        raise Forbidden("this link is invalid or has expired")
    try:
        size, content_type = storage.stat(key)
    except ObjectMissing as exc:
        raise NotFound("this file no longer exists") from exc
    headers = {"Content-Length": str(size), "Cache-Control": "private, no-store"}
    if filename:
        headers["Content-Disposition"] = f'attachment; filename="{quote(filename)}"'
    return StreamingResponse(storage.iter_chunks(key), media_type=content_type, headers=headers)
