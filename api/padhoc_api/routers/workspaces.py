"""Workspaces, members, tokens, purposes, settings, audit log, inbox."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from padhoc_api.deps import PrincipalDep, SessionDep, SettingsDep, WorkspaceDep
from padhoc_api.schemas import (
    MarkReadBody,
    MemberAdd,
    MemberRole,
    PreferencesUpdate,
    PurposeCreate,
    TokenCreate,
    WorkspaceCreate,
    WorkspaceUpdate,
)
from padhoc_core.db.models import AuditEvent, User
from padhoc_core.enums import Role, TokenKind
from padhoc_core.errors import Forbidden, NotFound, Unauthorized
from padhoc_core.services import approvals as approvals_service
from padhoc_core.services import auth as auth_service
from padhoc_core.services import notifications as notifications_service
from padhoc_core.services import workspaces as workspaces_service
from padhoc_core.services.common import parse_uuid

router = APIRouter(tags=["workspaces"])


def _workspace_view(ctx: WorkspaceDep) -> dict[str, Any]:
    ws = ctx.workspace
    return {
        "id": str(ws.id),
        "slug": ws.slug,
        "name": ws.name,
        "settings": ws.settings or {},
        "policy": ctx.policy.as_dict(),
        "role": ctx.principal.role,
        "created_at": ws.created_at.isoformat(),
    }


@router.post("/workspaces")
async def create_workspace(
    body: WorkspaceCreate, session: SessionDep, principal: PrincipalDep, settings: SettingsDep
) -> dict[str, Any]:
    if principal.user is None:
        raise Unauthorized("only logged-in users create workspaces")
    workspace = await workspaces_service.create_workspace(
        session,
        settings,
        name=body.name,
        slug=body.slug,
        owner=principal.user,
        actor=principal.actor(),
    )
    return {
        "id": str(workspace.id),
        "slug": workspace.slug,
        "name": workspace.name,
        "role": Role.OWNER,
    }


@router.get("/workspaces/{workspace_id}")
async def get_workspace(ctx: WorkspaceDep) -> dict[str, Any]:
    ctx.principal.require_member()
    return _workspace_view(ctx)


@router.patch("/workspaces/{workspace_id}")
async def update_workspace(
    body: WorkspaceUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    await workspaces_service.update_workspace(
        session,
        ctx.workspace,
        name=body.name,
        settings_patch=body.settings,
        actor=ctx.principal.actor(),
    )
    from padhoc_core.services.common import workspace_policy

    ctx.policy = workspace_policy(ctx.workspace, ctx.settings)
    return _workspace_view(ctx)


@router.get("/workspaces/{workspace_id}/public-key")
async def public_key(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    """The workspace's Ed25519 public key, for consumers who pin it when verifying manifests."""
    from padhoc_core.db.models import WorkspaceKeys

    keys = await session.get(WorkspaceKeys, ctx.workspace.id)
    if keys is None:
        raise NotFound("keys not found")
    return {"algorithm": "ed25519", "public_key": keys.signing_public_key}


# --- members ------------------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/members")
async def list_members(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_person_or_admin()
    rows = await workspaces_service.list_members(session, ctx.workspace.id)
    return {
        "items": [
            {
                "user_id": str(user.id),
                "email": user.email,
                "name": user.name,
                "role": membership.role,
                "since": membership.created_at.isoformat(),
            }
            for user, membership in rows
        ]
    }


@router.post("/workspaces/{workspace_id}/members")
async def add_member(body: MemberAdd, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    user = await auth_service.get_user_by_email(session, body.email)
    created = False
    if user is None:
        user = await auth_service.create_user(
            session,
            email=body.email,
            name=body.name,
            password=body.password,
            actor=ctx.principal.actor(),
            provisioned_by=ctx.workspace.id,
        )
        created = True
    elif body.password:
        raise Forbidden("the user exists already; they manage their own password")
    else:
        auth_service.check_attachable(user, ctx.workspace.id)
    membership = await workspaces_service.add_member(
        session, ctx.workspace, user=user, role=Role(body.role), actor=ctx.principal.actor()
    )
    return {
        "user_id": str(user.id),
        "email": user.email,
        "role": membership.role,
        "created": created,
    }


@router.patch("/workspaces/{workspace_id}/members/{user_id}")
async def change_role(
    user_id: uuid.UUID, body: MemberRole, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    membership = await workspaces_service.change_role(
        session, ctx.workspace, user_id=user_id, role=Role(body.role), actor=ctx.principal.actor()
    )
    return {"user_id": str(user_id), "role": membership.role}


@router.delete("/workspaces/{workspace_id}/members/{user_id}")
async def remove_member(
    user_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    await workspaces_service.remove_member(
        session, ctx.workspace, user_id=user_id, actor=ctx.principal.actor()
    )
    return {"ok": True}


# --- tokens -------------------------------------------------------------------------------------


def _token_view(token: Any) -> dict[str, Any]:
    return {
        "id": str(token.id),
        "kind": token.kind,
        "name": token.name,
        "prefix": token.prefix,
        "scopes": token.scopes,
        "destination_id": str(token.destination_id) if token.destination_id else None,
        "created_at": token.created_at.isoformat(),
        "expires_at": token.expires_at.isoformat() if token.expires_at else None,
        "last_used_at": token.last_used_at.isoformat() if token.last_used_at else None,
        "revoked_at": token.revoked_at.isoformat() if token.revoked_at else None,
    }


@router.get("/workspaces/{workspace_id}/tokens")
async def list_tokens(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    return {
        "items": [
            _token_view(t) for t in await auth_service.list_api_tokens(session, ctx.workspace.id)
        ]
    }


@router.post("/workspaces/{workspace_id}/tokens")
async def create_token(body: TokenCreate, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    token, secret = await auth_service.create_api_token(
        session,
        workspace_id=ctx.workspace.id,
        kind=TokenKind(body.kind),
        name=body.name,
        source_ids=[parse_uuid(s, "source") for s in body.source_ids] if body.source_ids else None,
        purposes=body.purposes,
        destination_id=parse_uuid(body.destination_id, "destination")
        if body.destination_id
        else None,
        expires_at=body.expires_at,
        created_by=ctx.principal.user,
        actor=ctx.principal.actor(),
        destination_ids=[parse_uuid(d, "destination") for d in body.destination_ids]
        if body.destination_ids
        else None,
        carry_deliveries=body.carry_deliveries,
        max_delivery_rows=body.max_delivery_rows,
    )
    return {
        **_token_view(token),
        "token": secret,
        "note": "store this token now; it is not shown again",
    }


@router.delete("/workspaces/{workspace_id}/tokens/{token_id}")
async def revoke_token(
    token_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    token = await auth_service.revoke_api_token(
        session, ctx.workspace.id, token_id, ctx.principal.actor()
    )
    return _token_view(token)


# --- purposes -----------------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/purposes")
async def list_purposes(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    return {
        "items": [
            {"id": str(p.id), "slug": p.slug, "name": p.name, "description": p.description}
            for p in await workspaces_service.list_purposes(session, ctx.workspace.id)
        ]
    }


@router.post("/workspaces/{workspace_id}/purposes")
async def create_purpose(
    body: PurposeCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    purpose = await workspaces_service.create_purpose(
        session,
        ctx.workspace,
        slug=body.slug,
        name=body.name,
        description=body.description,
        actor=ctx.principal.actor(),
    )
    return {
        "id": str(purpose.id),
        "slug": purpose.slug,
        "name": purpose.name,
        "description": purpose.description,
    }


@router.delete("/workspaces/{workspace_id}/purposes/{slug}")
async def delete_purpose(slug: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    await workspaces_service.delete_purpose(
        session, ctx.workspace, slug=slug, actor=ctx.principal.actor()
    )
    return {"ok": True}


# --- audit log ----------------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/audit")
async def audit_log(
    ctx: WorkspaceDep,
    session: SessionDep,
    limit: int = Query(default=100, ge=1, le=500),
    before_id: int | None = None,
    action: str | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    since: datetime | None = None,
) -> dict[str, Any]:
    # Events carry exact counts (rows sealed, a transport's result), addresses and who did what:
    # people only, like approvals.
    ctx.principal.require_person()
    query = select(AuditEvent).where(AuditEvent.workspace_id == ctx.workspace.id)
    if before_id is not None:
        query = query.where(AuditEvent.id < before_id)
    if action:
        query = query.where(AuditEvent.action.like(f"{action}%"))
    if object_type:
        query = query.where(AuditEvent.object_type == object_type)
    if object_id:
        query = query.where(AuditEvent.object_id == object_id)
    if since is not None:
        query = query.where(AuditEvent.at >= since)
    result = await session.execute(query.order_by(AuditEvent.id.desc()).limit(limit))
    items = [
        {
            "id": event.id,
            "at": event.at.isoformat(),
            "actor_type": event.actor_type,
            "actor_id": event.actor_id,
            "actor_label": event.actor_label,
            "action": event.action,
            "object_type": event.object_type,
            "object_id": event.object_id,
            "details": event.details,
            "ip": event.ip,
        }
        for event in result.scalars()
    ]
    return {"items": items, "next_before_id": items[-1]["id"] if len(items) == limit else None}


# --- inbox --------------------------------------------------------------------------------------


@router.get("/workspaces/{workspace_id}/inbox")
async def inbox(
    ctx: WorkspaceDep,
    session: SessionDep,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    if ctx.principal.user is None:
        raise Forbidden("the inbox belongs to logged-in users")
    items = await notifications_service.inbox(
        session, ctx.workspace.id, ctx.principal.user.id, unread_only=unread_only, limit=limit
    )
    unread = await notifications_service.unread_count(
        session, ctx.workspace.id, ctx.principal.user.id
    )
    pending = (
        await approvals_service.list_approvals(
            session, ctx.workspace.id, ctx.principal, status="pending", limit=50
        )
        if ctx.principal.role and ctx.principal.role.can_approve
        else []
    )
    return {
        "unread": unread,
        "pending_approvals": len(pending),
        "items": [notifications_service.notification_view(n) for n in items],
    }


@router.post("/workspaces/{workspace_id}/inbox/read")
async def mark_read(body: MarkReadBody, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    if ctx.principal.user is None:
        raise Forbidden("the inbox belongs to logged-in users")
    ids = [parse_uuid(i, "notification") for i in body.ids] if body.ids else None
    count = await notifications_service.mark_read(
        session, ctx.workspace.id, ctx.principal.user.id, ids
    )
    return {"marked": count}


@router.get("/workspaces/{workspace_id}/notification-preferences")
async def get_preferences(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    if ctx.principal.user is None:
        raise Forbidden("preferences belong to logged-in users")
    return {
        "preferences": await notifications_service.preferences(
            session, ctx.workspace.id, ctx.principal.user.id
        ),
        "email_enabled": ctx.settings.email_enabled,
    }


@router.put("/workspaces/{workspace_id}/notification-preferences")
async def set_preferences(
    body: PreferencesUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    if ctx.principal.user is None:
        raise Forbidden("preferences belong to logged-in users")
    return {
        "preferences": await notifications_service.set_preferences(
            session, ctx.workspace.id, ctx.principal.user.id, body.preferences
        )
    }


@router.get("/workspaces/{workspace_id}/users/{user_id}")
async def user_summary(
    user_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_person_or_admin()
    role = await workspaces_service.membership_role(session, ctx.workspace.id, user_id)
    if role is None:
        raise NotFound("user is not a member")
    user = await session.get(User, user_id)
    assert user is not None
    return {"id": str(user.id), "email": user.email, "name": user.name, "role": role}
