"""Feeds: the address a platform pulls an approved list from (ADR 0011). Authenticated by the
secret in the path, which only the destination's admin has seen."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from padhoc_api.deps import SessionDep, StorageDep
from padhoc_core.services import feeds as feeds_service

router = APIRouter(tags=["feeds"])


@router.get("/feeds/{secret}/{list_file}")
async def fetch_feed(
    secret: str, list_file: str, request: Request, session: SessionDep, storage: StorageDep
) -> Response:
    """The latest approved CSV for one list name, e.g. ``/feeds/<secret>/weekly-newsletter.csv``."""
    feed = await feeds_service.fetch(
        session,
        storage,
        secret=secret,
        list_slug=list_file.removesuffix(".csv"),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return Response(
        content=feed.body,
        media_type="text/csv; charset=utf-8",
        headers={
            "ETag": f'"{feed.fingerprint}"',
            "Cache-Control": "no-store",
            "X-Padhoc-Fingerprint": feed.fingerprint,
            "X-Padhoc-Snapshot": str(feed.snapshot_number),
        },
    )
