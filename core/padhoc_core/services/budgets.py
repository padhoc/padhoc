"""Per-token hourly budgets for work a token can repeat at will: previews, snapshots, delivery
requests and proposals. Each attempt is an audit event, committed on its own, so an attempt
that fails afterwards still counts and stays visible."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.errors import RateLimited
from padhoc_core.services.common import Principal


async def claim(
    session: AsyncSession,
    principal: Principal,
    *,
    workspace_id: uuid.UUID,
    action: str,
    limit: int,
    object_type: str,
    object_id: uuid.UUID | None,
    details: dict[str, Any],
) -> None:
    """Record an attempt and refuse a token past ``limit`` attempts in the last hour. Call it
    once the request is valid, right before the work starts. A token's attempts queue on a
    lock, so concurrent ones cannot all read the same count. People are recorded, not
    limited."""
    async with AsyncSession(bind=session.bind, expire_on_commit=False) as own:
        if principal.token is not None:
            await own.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"rate:{principal.token.id}:{action}"},
            )
            count = await audit.count_recent_actions(
                own, actor_id=str(principal.token.id), action=action, window=timedelta(hours=1)
            )
            if count >= limit:
                raise RateLimited(
                    f"rate limit reached: {limit} {action} per hour per token",
                    details={"limit": limit, "window": "1h"},
                )
        audit.record(
            own,
            workspace_id=workspace_id,
            actor=principal.actor(),
            action=action,
            object_type=object_type,
            object_id=object_id,
            details=details,
        )
        await own.commit()
