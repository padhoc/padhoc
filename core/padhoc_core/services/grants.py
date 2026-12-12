"""Grants: a consumer with a service token fetches an approved snapshot through short-lived
presigned URLs plus the signed manifest. The agent never sees these URLs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.config import Settings
from padhoc_core.db.models import Delivery, Destination, Grant, Snapshot, Workspace, WorkspaceKeys
from padhoc_core.enums import DeliveryStatus
from padhoc_core.errors import Forbidden, InvalidState
from padhoc_core.services import deliveries as deliveries_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import snapshots as snapshots_service
from padhoc_core.services.common import Principal
from padhoc_core.storage import Storage, snapshot_prefix


async def issue_grant(
    session: AsyncSession,
    settings: Settings,
    storage: Storage,
    workspace: Workspace,
    principal: Principal,
    *,
    snapshot: Snapshot,
) -> dict[str, Any]:
    token = principal.require_service()
    if token.destination_id is None:
        raise Forbidden("service token is not bound to a destination")
    snapshots_service.require_deliverable(snapshot)
    result = await session.execute(
        select(Delivery)
        .where(
            Delivery.snapshot_id == snapshot.id,
            Delivery.destination_id == token.destination_id,
            Delivery.status.in_([DeliveryStatus.APPROVED, DeliveryStatus.DELIVERED]),
        )
        .order_by(Delivery.created_at.desc())
        .limit(1)
    )
    delivery = result.scalar_one_or_none()
    if delivery is None:
        raise Forbidden(
            "no approved delivery of this snapshot to your destination", code="not_approved"
        )
    destination = await session.get(Destination, token.destination_id)
    if destination is None or not destinations_service.usable(destination):
        raise InvalidState("destination is disabled", code="destination_disabled")
    keys = await session.get(WorkspaceKeys, workspace.id)

    prefix = snapshot_prefix(str(workspace.id), str(snapshot.id))
    ttl = settings.presign_ttl_seconds
    files: list[dict[str, str]] = []
    for entry in snapshot.files or []:
        files.append(
            {"path": entry["path"], "url": storage.presign_get(prefix + entry["path"], ttl)}
        )
    membership_path = (snapshot.membership or {}).get("path")
    if membership_path:
        files.append(
            {"path": membership_path, "url": storage.presign_get(prefix + membership_path, ttl)}
        )

    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    grant = Grant(
        workspace_id=workspace.id,
        snapshot_id=snapshot.id,
        delivery_id=delivery.id,
        destination_id=destination.id,
        token_id=token.id,
        fingerprint=snapshot.fingerprint or "",
        files=[f["path"] for f in files],
        expires_at=expires_at,
    )
    session.add(grant)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="grant.issued",
        object_type="grant",
        object_id=grant.id,
        details={
            "snapshot_id": str(snapshot.id),
            "snapshot_number": snapshot.number,
            "fingerprint": snapshot.fingerprint,
            "destination": destination.slug,
            "delivery_id": str(delivery.id),
            "expires_at": expires_at.isoformat(),
        },
    )
    if delivery.status != DeliveryStatus.DELIVERED:
        await deliveries_service.mark_delivered(
            session,
            settings,
            workspace,
            delivery,
            result={"first_grant_id": str(grant.id)},
            actor=principal.actor(),
        )
    return {
        "grant_id": str(grant.id),
        "snapshot_id": str(snapshot.id),
        "fingerprint": snapshot.fingerprint,
        "expires_at": expires_at.isoformat(),
        "manifest": snapshot.manifest,
        "signature": snapshot.signature,
        "public_key": keys.signing_public_key if keys else None,
        "files": files,
    }
