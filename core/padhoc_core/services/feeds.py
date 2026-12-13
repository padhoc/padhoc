"""Feeds (ADR 0011): a stable address per destination and list name that serves the latest
approved rendition, for platforms that pull on their own schedule.

The address carries a secret only its admin has seen. Every fetch is checked like a delivery
(approval for this fingerprint, snapshot still active, file hash) and written to the audit log.
A fetched file stays in the feed until a newer approval replaces it, so a deletion request can
still clean it: an approved, undelivered delivery moves to the child snapshot (deletion.py).
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.crypto import hash_token
from padhoc_core.db.models import Delivery, Destination, Rendition, Snapshot
from padhoc_core.enums import (
    ActorType,
    ApprovalStatus,
    DeliveryStatus,
    DestinationState,
    DestinationType,
    RenditionStatus,
)
from padhoc_core.errors import NotFound, PadhocError
from padhoc_core.renditions import rendition_prefix
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import feed_slug
from padhoc_core.storage import Storage


class FeedGone(PadhocError):
    status = 410
    code = "feed_gone"


def _read_verified(storage: Storage, key: str, sha256: str) -> bytes | None:
    """The file, or None when it no longer matches its fingerprint."""
    body = storage.get_bytes(key)
    return body if hashlib.sha256(body).hexdigest() == sha256 else None


@dataclass(slots=True)
class FeedFile:
    body: bytes
    fingerprint: str
    snapshot_number: int
    delivery_id: str


async def fetch(
    session: AsyncSession,
    storage: Storage,
    *,
    secret: str,
    list_slug: str,
    ip: str | None,
    user_agent: str | None,
) -> FeedFile:
    """The file a platform gets at ``/feeds/<secret>/<list_slug>.csv``."""
    result = await session.execute(
        select(Destination).where(Destination.feed_secret_hash == hash_token(secret))
    )
    destination = result.scalar_one_or_none()
    if (
        destination is None
        or destination.type != DestinationType.FEED
        or destination.state != DestinationState.ACTIVE
        or not destination.enabled
    ):
        raise NotFound("unknown feed", code="unknown_feed")
    deliveries = await session.execute(
        select(Delivery)
        .where(
            Delivery.destination_id == destination.id,
            Delivery.status == DeliveryStatus.APPROVED,
        )
        .order_by(Delivery.created_at.desc())
        .limit(200)
    )
    # feed_slug, not slugify: a name with no letter or digit, approved before such names were
    # refused, has no address, and must not turn every other list of the feed into an error.
    delivery = next((d for d in deliveries.scalars() if feed_slug(d.list_name) == list_slug), None)
    if delivery is None:
        raise NotFound("no approved file under this list name", code="unknown_feed_list")
    snapshot = await session.get(Snapshot, delivery.snapshot_id)
    approval = await deliveries_service.approval_for_delivery(session, delivery.id)
    rendition = await session.get(Rendition, approval.rendition_id) if approval else None
    if (
        snapshot is None
        or approval is None
        or approval.status != ApprovalStatus.APPROVED
        or rendition is None
        or rendition.status != RenditionStatus.SEALED
        or approval.fingerprint != rendition.fingerprint
        or len(rendition.files or []) != 1
    ):
        raise FeedGone("the file in this feed is no longer approved")
    if not snapshots_service.is_active(snapshot):
        raise FeedGone("the file in this feed has expired")
    entry = (rendition.files or [])[0]
    prefix = rendition_prefix(str(snapshot.workspace_id), str(snapshot.id), str(rendition.id))
    # The whole list, read and hashed in a thread: on the event loop it held up every other
    # request for as long as the transfer and the hash took, on every fetch.
    body = await asyncio.to_thread(
        _read_verified, storage, prefix + str(entry["path"]), str(entry["sha256"])
    )
    if body is None:
        raise FeedGone("the stored file does not match its fingerprint")

    now = datetime.now(UTC).isoformat()
    previous = dict(delivery.result or {})
    delivery.result = {
        **previous,
        "fetches": int(previous.get("fetches", 0)) + 1,
        "first_fetched_at": previous.get("first_fetched_at") or now,
        "last_fetched_at": now,
    }
    audit.record(
        session,
        workspace_id=delivery.workspace_id,
        actor=Actor(ActorType.SYSTEM, None, "feed", ip),
        action="feed.fetched",
        object_type="delivery",
        object_id=delivery.id,
        details={
            "destination": destination.slug,
            "list_name": delivery.list_name,
            "fingerprint": rendition.fingerprint,
            "rows": rendition.row_count,
            "user_agent": (user_agent or "")[:200],
        },
    )
    return FeedFile(
        body=body,
        fingerprint=str(rendition.fingerprint),
        snapshot_number=snapshot.number,
        delivery_id=str(delivery.id),
    )
