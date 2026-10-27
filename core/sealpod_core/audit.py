"""Audit log helper. Every row is written in the caller's transaction."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from sealpod_core.db.models import AuditEvent
from sealpod_core.enums import ActorType


@dataclass(frozen=True, slots=True)
class Actor:
    type: ActorType
    id: str | None = None
    label: str | None = None
    ip: str | None = None

    @classmethod
    def system(cls, label: str = "system") -> Actor:
        return cls(ActorType.SYSTEM, None, label)

    @classmethod
    def user(cls, user_id: uuid.UUID, label: str, ip: str | None = None) -> Actor:
        return cls(ActorType.USER, str(user_id), label, ip)

    @classmethod
    def token(cls, token_id: uuid.UUID, label: str, ip: str | None = None) -> Actor:
        return cls(ActorType.TOKEN, str(token_id), label, ip)


def record(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID | None,
    actor: Actor,
    action: str,
    object_type: str | None = None,
    object_id: uuid.UUID | str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        workspace_id=workspace_id,
        actor_type=actor.type,
        actor_id=actor.id,
        actor_label=actor.label,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id is not None else None,
        details=details or {},
        ip=actor.ip,
    )
    session.add(event)
    return event


async def count_recent_actions(
    session: AsyncSession, *, actor_id: str, action: str, window: timedelta
) -> int:
    since = datetime.now(UTC) - window
    result = await session.execute(
        select(func.count())
        .select_from(AuditEvent)
        .where(AuditEvent.actor_id == actor_id, AuditEvent.action == action, AuditEvent.at >= since)
    )
    return int(result.scalar_one())
