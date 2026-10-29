"""Rendition records: started when a delivery is requested, sealed by the worker, shown to the
approver. The rendering itself is ``padhoc_core.renditions`` (pure, no database)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import jobs
from padhoc_core.db.models import Delivery, Destination, Rendition, Snapshot
from padhoc_core.enums import RenditionStatus
from padhoc_core.renditions import HASHED_RECIPES, Recipe
from padhoc_core.services import outbox


async def current_rendition(session: AsyncSession, delivery_id: uuid.UUID) -> Rendition | None:
    """The delivery's latest rendition that was not superseded (an erasure re-renders)."""
    result = await session.execute(
        select(Rendition)
        .where(Rendition.delivery_id == delivery_id, Rendition.status != RenditionStatus.SUPERSEDED)
        .order_by(Rendition.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def start_rendition(
    session: AsyncSession,
    *,
    delivery: Delivery,
    destination: Destination,
    snapshot: Snapshot,
    recipe: Recipe,
    context: dict[str, Any] | None = None,
) -> Rendition:
    """Record a rendition and queue the worker job that renders and seals it."""
    rendition = Rendition(
        workspace_id=delivery.workspace_id,
        snapshot_id=snapshot.id,
        delivery_id=delivery.id,
        destination_id=destination.id,
        recipe=recipe.as_dict(),
        recipe_sha256=recipe.sha256,
        status=RenditionStatus.RENDERING,
        context=dict(context or {}),
    )
    session.add(rendition)
    await session.flush()
    outbox.enqueue(
        session,
        jobs.RENDER_DELIVERY,
        queue=jobs.QUEUE_EXPORTS,
        lock=f"rendition:{rendition.id}",
        rendition_id=str(rendition.id),
    )
    return rendition


def rendition_view(rendition: Rendition) -> dict[str, Any]:
    """What agents and approvers see of a rendition: the shape of the file, never its rows."""
    recipe = rendition.recipe or {}
    return {
        "id": str(rendition.id),
        "status": rendition.status,
        "recipe": {"name": recipe.get("name"), "version": recipe.get("version")},
        "recipe_sha256": rendition.recipe_sha256,
        "hashed": recipe.get("name") in HASHED_RECIPES,
        "format": "csv",
        "header": list(rendition.header or []),
        "rows": rendition.row_count,
        "skipped": rendition.skipped_count,
        "files": len(rendition.files or []),
        "fingerprint": rendition.fingerprint,
        "sealed_at": rendition.sealed_at.isoformat() if rendition.sealed_at else None,
        "data_deleted_at": rendition.data_deleted_at.isoformat()
        if rendition.data_deleted_at
        else None,
        "error": rendition.error,
    }
