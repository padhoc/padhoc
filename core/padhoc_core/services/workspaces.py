"""Workspaces, members and per-workspace keys."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import generate_workspace_keys
from padhoc_core.db.models import Membership, Purpose, User, Workspace, WorkspaceKeys
from padhoc_core.enums import Role
from padhoc_core.errors import Conflict, NotFound, ValidationFailed
from padhoc_core.services.common import slugify, validate_slug

DEFAULT_PURPOSES: list[tuple[str, str, str]] = [
    ("marketing", "Marketing", "Commercial messages to people who consented"),
    ("service", "Service", "Transactional and service messages"),
    (
        "legal_notice",
        "Legal notice",
        "Mandatory notices: incidents, recalls, price changes, breaches",
    ),
    ("analysis", "Analysis", "Internal analysis and reproducible datasets"),
]


async def create_workspace(
    session: AsyncSession,
    settings: Settings,
    *,
    name: str,
    slug: str | None,
    owner: User | None,
    actor: Actor,
) -> Workspace:
    if not name.strip():
        raise ValidationFailed("a workspace needs a name")
    if slug:
        slug = validate_slug(slug)
        existing = await session.execute(select(Workspace).where(Workspace.slug == slug))
        if existing.scalar_one_or_none() is not None:
            raise Conflict(f"workspace slug {slug!r} is already taken")
    else:
        slug = await _free_slug(session, name)
    workspace = Workspace(name=name.strip(), slug=slug)
    session.add(workspace)
    await session.flush()
    keys = generate_workspace_keys(settings.master_key_bytes, str(workspace.id))
    session.add(
        WorkspaceKeys(
            workspace_id=workspace.id,
            hmac_key_enc=keys.hmac_key_enc,
            signing_key_enc=keys.signing_key_enc,
            signing_public_key=keys.signing_public_key,
            dek_enc=keys.dek_enc,
        )
    )
    if owner is not None:
        session.add(Membership(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER))
    for purpose_slug, purpose_name, description in DEFAULT_PURPOSES:
        session.add(
            Purpose(
                workspace_id=workspace.id,
                slug=purpose_slug,
                name=purpose_name,
                description=description,
            )
        )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="workspace.created",
        object_type="workspace",
        object_id=workspace.id,
        details={"slug": slug},
    )
    return workspace


_SLUG_LENGTH = 64  # what `slugify` cuts to and the column holds


async def _free_slug(session: AsyncSession, name: str) -> str:
    """A slug for a workspace that was only given a name: the name's slug, numbered when another
    workspace has it. Two workspaces may share a name, and whoever creates the second one cannot
    see the first, so a taken slug is not theirs to resolve."""
    try:
        base = slugify(name)
    except ValidationFailed:
        base = "workspace"  # a name without a letter or digit the slug alphabet has
    # A long slug is cut to make room for its number, so look for what the numbered ones share.
    shared = base[: _SLUG_LENGTH - 8]
    result = await session.execute(
        select(Workspace.slug).where(Workspace.slug.startswith(shared, autoescape=True))
    )
    taken = set(result.scalars())
    slug, number = base, 1
    while slug in taken:
        number += 1
        suffix = f"-{number}"
        slug = base[: _SLUG_LENGTH - len(suffix)].rstrip("-") + suffix
    return slug


async def update_workspace(
    session: AsyncSession,
    workspace: Workspace,
    *,
    name: str | None,
    settings_patch: dict[str, Any] | None,
    actor: Actor,
) -> Workspace:
    changes: dict[str, Any] = {}
    if name is not None and name.strip() and name.strip() != workspace.name:
        workspace.name = name.strip()
        changes["name"] = workspace.name
    if settings_patch:
        allowed = {
            "default_ttl_days",
            "max_ttl_days",
            "k_anonymity",
            "audit_retention_days",
            "rate_limit_previews_per_hour",
            "rate_limit_snapshots_per_hour",
            "rate_limit_deliveries_per_hour",
            "rate_limit_proposals_per_hour",
            "default_max_rows",
        }
        unknown = set(settings_patch) - allowed
        if unknown:
            raise ValidationFailed(f"unknown settings: {sorted(unknown)}")
        merged = dict(workspace.settings or {})
        for key, value in settings_patch.items():
            if value is None:
                merged.pop(key, None)
            elif isinstance(value, int) and value > 0:
                merged[key] = value
            else:
                raise ValidationFailed(f"setting {key} must be a positive integer")
        workspace.settings = merged
        changes["settings"] = settings_patch
    if changes:
        audit.record(
            session,
            workspace_id=workspace.id,
            actor=actor,
            action="workspace.updated",
            object_type="workspace",
            object_id=workspace.id,
            details=changes,
        )
    return workspace


async def list_workspaces_for_user(
    session: AsyncSession, user_id: uuid.UUID
) -> list[tuple[Workspace, Role]]:
    result = await session.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user_id, Workspace.deleted_at.is_(None))
        .order_by(Workspace.created_at)
    )
    return [(workspace, Role(role)) for workspace, role in result.all()]


async def membership_role(
    session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Role | None:
    membership = await session.get(Membership, (workspace_id, user_id))
    return Role(membership.role) if membership else None


async def list_members(
    session: AsyncSession, workspace_id: uuid.UUID
) -> list[tuple[User, Membership]]:
    result = await session.execute(
        select(User, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.workspace_id == workspace_id)
        .order_by(Membership.created_at)
    )
    return list(result.all())


async def add_member(
    session: AsyncSession, workspace: Workspace, *, user: User, role: Role, actor: Actor
) -> Membership:
    existing = await session.get(Membership, (workspace.id, user.id))
    if existing is not None:
        raise Conflict("user is already a member")
    membership = Membership(workspace_id=workspace.id, user_id=user.id, role=role)
    session.add(membership)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="member.added",
        object_type="user",
        object_id=user.id,
        details={"role": role, "email": user.email},
    )
    return membership


async def change_role(
    session: AsyncSession, workspace: Workspace, *, user_id: uuid.UUID, role: Role, actor: Actor
) -> Membership:
    membership = await session.get(Membership, (workspace.id, user_id))
    if membership is None:
        raise NotFound("member not found")
    if Role(membership.role) == Role.OWNER and role != Role.OWNER:
        await _ensure_another_owner(session, workspace.id, user_id)
    membership.role = role
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="member.role_changed",
        object_type="user",
        object_id=user_id,
        details={"role": role},
    )
    return membership


async def remove_member(
    session: AsyncSession, workspace: Workspace, *, user_id: uuid.UUID, actor: Actor
) -> None:
    membership = await session.get(Membership, (workspace.id, user_id))
    if membership is None:
        raise NotFound("member not found")
    if Role(membership.role) == Role.OWNER:
        await _ensure_another_owner(session, workspace.id, user_id)
    await session.delete(membership)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="member.removed",
        object_type="user",
        object_id=user_id,
    )


async def _ensure_another_owner(
    session: AsyncSession, workspace_id: uuid.UUID, except_user: uuid.UUID
) -> None:
    result = await session.execute(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.role == Role.OWNER,
            Membership.user_id != except_user,
        )
    )
    if result.first() is None:
        raise ValidationFailed("a workspace needs at least one owner")


async def shred_workspace_keys(
    session: AsyncSession, workspace: Workspace, *, actor: Actor
) -> None:
    """Crypto-shredding: destroy the HMAC key so every membership index becomes meaningless."""
    keys = await session.get(WorkspaceKeys, workspace.id)
    if keys is None:
        raise NotFound("workspace keys not found")
    keys.hmac_key_enc = ""
    keys.dek_enc = ""
    keys.signing_key_enc = ""
    keys.shredded_at = datetime.now(UTC)
    workspace.deleted_at = datetime.now(UTC)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="workspace.shredded",
        object_type="workspace",
        object_id=workspace.id,
    )


async def list_purposes(session: AsyncSession, workspace_id: uuid.UUID) -> list[Purpose]:
    result = await session.execute(
        select(Purpose).where(Purpose.workspace_id == workspace_id).order_by(Purpose.slug)
    )
    return list(result.scalars())


async def get_purpose(session: AsyncSession, workspace_id: uuid.UUID, slug: str) -> Purpose:
    result = await session.execute(
        select(Purpose).where(Purpose.workspace_id == workspace_id, Purpose.slug == slug)
    )
    purpose = result.scalar_one_or_none()
    if purpose is None:
        raise NotFound(f"purpose {slug!r} not found", code="unknown_purpose")
    return purpose


async def create_purpose(
    session: AsyncSession,
    workspace: Workspace,
    *,
    slug: str,
    name: str,
    description: str | None,
    actor: Actor,
) -> Purpose:
    validate_slug(slug, "purpose slug")
    if slug.replace("-", "_") != slug:
        raise ValidationFailed("purpose slugs use underscores, not dashes")
    existing = await session.execute(
        select(Purpose).where(Purpose.workspace_id == workspace.id, Purpose.slug == slug)
    )
    if existing.scalar_one_or_none() is not None:
        raise Conflict(f"purpose {slug!r} exists")
    purpose = Purpose(workspace_id=workspace.id, slug=slug, name=name, description=description)
    session.add(purpose)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="purpose.created",
        object_type="purpose",
        object_id=purpose.id,
        details={"slug": slug},
    )
    return purpose


async def delete_purpose(
    session: AsyncSession, workspace: Workspace, *, slug: str, actor: Actor
) -> None:
    purpose = await get_purpose(session, workspace.id, slug)
    await session.delete(purpose)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="purpose.deleted",
        object_type="purpose",
        object_id=purpose.id,
        details={"slug": slug},
    )
