"""Destinations an agent proposes (ADR 0009). A proposal names a platform and an account the agent
would deliver into with its own credentials; it stays disabled until an admin activates it."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit, renditions
from padhoc_core.config import Settings
from padhoc_core.db.models import Destination, Workspace
from padhoc_core.enums import DestinationState, DestinationType, NotificationType
from padhoc_core.errors import Conflict, InvalidState, ValidationFailed
from padhoc_core.services import budgets
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services.common import Principal, slugify, workspace_policy


async def propose_destination(
    session: AsyncSession,
    settings: Settings,
    workspace: Workspace,
    principal: Principal,
    *,
    name: str,
    platform: str,
    account: str,
    accepted_key_types: list[str] | None,
    attribute_mapping: dict[str, str] | None,
    recipe: str | None,
    note: str | None,
) -> Destination:
    principal.require_agent()
    slug = slugify(name)
    existing = await session.execute(
        select(Destination).where(
            Destination.workspace_id == workspace.id, Destination.slug == slug
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise Conflict(f"destination {slug!r} exists", code="destination_exists")
    config: dict[str, Any] = {"platform": platform, "account": account}
    if recipe:
        config["recipe"] = recipe
    clean = destinations_service.validate_config(DestinationType.AGENT, config)
    allowed = renditions.PLATFORM_KEY_TYPES[str(clean["platform"])]
    accepted = accepted_key_types or list(allowed)
    if any(key_type not in allowed for key_type in accepted):
        raise ValidationFailed(f"{platform} takes keys of type {allowed}")
    await budgets.claim(
        session,
        principal,
        workspace_id=workspace.id,
        action="proposal.attempt",
        limit=workspace_policy(workspace, settings).rate_limit_proposals_per_hour,
        object_type="workspace",
        object_id=workspace.id,
        details={"destination": slug},
    )
    destination = Destination(
        workspace_id=workspace.id,
        slug=slug,
        name=name.strip()[:200],
        type=DestinationType.AGENT,
        config=clean,
        accepted_key_types=accepted,
        attribute_mapping=dict(attribute_mapping or {}),
        auto_approve=[],
        enabled=False,
        state=DestinationState.PROPOSED,
        proposed_by_token_id=principal.token.id if principal.token else None,
        proposal_note=(note or "").strip()[:1000] or None,
    )
    session.add(destination)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=principal.actor(),
        action="destination.proposed",
        object_type="destination",
        object_id=destination.id,
        details={"slug": slug, "platform": clean["platform"], "account": clean["account"]},
    )
    await notifications_service.emit(
        session,
        workspace,
        type=NotificationType.DESTINATION_PROPOSED,
        title=f"Destination proposed: {destination.name}",
        body=f"{principal.label} proposes delivering to {clean['platform']} account {clean['account']}. Nothing can be delivered there until an admin activates it.",
        link=f"{settings.base_url.rstrip('/')}/w/{workspace.id}/destinations/{destination.id}",
    )
    return destination


async def decide_proposal(
    session: AsyncSession,
    destination: Destination,
    principal: Principal,
    *,
    activate: bool,
) -> Destination:
    """An admin activates or declines a proposed destination."""
    principal.require_manage()
    if destination.state != DestinationState.PROPOSED:
        raise InvalidState(f"destination is {destination.state}", code="destination_not_proposed")
    if activate:
        destination.state = DestinationState.ACTIVE
        destination.enabled = True
        destination.activated_at = datetime.now(UTC)
    else:
        destination.state = DestinationState.DECLINED
        destination.enabled = False
    audit.record(
        session,
        workspace_id=destination.workspace_id,
        actor=principal.actor(),
        action="destination.activated" if activate else "destination.declined",
        object_type="destination",
        object_id=destination.id,
        details={"slug": destination.slug, "config": destination.config},
    )
    return destination
