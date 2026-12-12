"""Login, setup, sessions, magic links and ``/me``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from padhoc_api.deps import SESSION_COOKIE, PrincipalDep, SessionDep, SettingsDep, client_ip
from padhoc_api.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    MagicLinkConsume,
    MagicLinkRequest,
    SetupRequest,
)
from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.crypto import verify_password
from padhoc_core.enums import Role
from padhoc_core.errors import Unauthorized, ValidationFailed
from padhoc_core.services import auth as auth_service
from padhoc_core.services import workspaces as workspaces_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(response: Response, settings: Any, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


@router.get("/status")
async def status(session: SessionDep) -> dict[str, Any]:
    """Whether setup is still needed. Public, so the console can show the right first page."""
    users = await auth_service.count_users(session)
    from padhoc_core.config import get_settings

    settings = get_settings()
    return {"needs_setup": users == 0, "email_enabled": settings.email_enabled, "version": "0.1.0"}


@router.post("/setup")
async def setup(
    body: SetupRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Create the first admin and their workspace with the one-time setup token from the logs."""
    await auth_service.consume_setup_token(session, body.token)
    ip = client_ip(request)
    actor = Actor.system("setup")
    user = await auth_service.create_user(
        session, email=body.email, name=body.name or body.email, password=body.password, actor=actor
    )
    workspace = await workspaces_service.create_workspace(
        session,
        settings,
        name=body.workspace_name,
        slug=None,
        owner=user,
        actor=Actor.user(user.id, user.email, ip),
    )
    token = await auth_service.create_session(
        session, settings, user, ip=ip, user_agent=request.headers.get("user-agent")
    )
    audit.record(
        session,
        workspace_id=None,
        actor=Actor.user(user.id, user.email, ip),
        action="setup.completed",
        details={"workspace": workspace.slug},
    )
    _set_cookie(response, settings, token)
    return {
        "user": _user_view(user),
        "workspace": {
            "id": str(workspace.id),
            "slug": workspace.slug,
            "name": workspace.name,
            "role": Role.OWNER,
        },
    }


@router.post("/login")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    user, token = await auth_service.login_with_password(
        session,
        settings,
        email=body.email,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_cookie(response, settings, token)
    return {"user": _user_view(user)}


@router.post("/logout")
async def logout(request: Request, response: Response, session: SessionDep) -> dict[str, Any]:
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        await auth_service.logout(session, cookie)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/magic-link")
async def request_magic_link(
    body: MagicLinkRequest, request: Request, session: SessionDep, settings: SettingsDep
) -> dict[str, Any]:
    """Always answers OK (no account enumeration). Sends nothing when e-mail is not configured."""
    if not settings.email_enabled:
        raise ValidationFailed(
            "magic links need e-mail to be configured", code="email_not_configured"
        )
    user = await auth_service.get_user_by_email(session, body.email)
    if user is not None and user.is_active:
        token = await auth_service.create_magic_link(session, settings, user)
        from padhoc_core.notify.email import sender_from_settings

        sender = sender_from_settings(settings)
        link = f"{settings.base_url.rstrip('/')}/login/magic?token={token}"
        if sender is not None:
            await sender.send(
                to=user.email,
                subject="[Padhoc] Your login link",
                text=f"Open this link to log in (valid {settings.magic_link_ttl_minutes} minutes):\n\n{link}\n\nIf you did not request it, ignore this e-mail.",
            )
        audit.record(
            session,
            workspace_id=None,
            actor=Actor.user(user.id, user.email, client_ip(request)),
            action="login.magic_link_sent",
        )
    return {"ok": True}


@router.post("/magic-link/consume")
async def consume_magic_link(
    body: MagicLinkConsume,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, Any]:
    user, token = await auth_service.consume_magic_link(
        session,
        settings,
        body.token,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    _set_cookie(response, settings, token)
    return {"user": _user_view(user)}


@router.get("/me")
@router.get("/../me", include_in_schema=False)
async def me(session: SessionDep, principal: PrincipalDep) -> dict[str, Any]:
    if principal.user is not None:
        memberships = await workspaces_service.list_workspaces_for_user(session, principal.user.id)
        return {
            "kind": "user",
            "user": _user_view(principal.user),
            "workspaces": [
                {"id": str(ws.id), "slug": ws.slug, "name": ws.name, "role": role}
                for ws, role in memberships
            ],
        }
    assert principal.token is not None
    token = principal.token
    return {
        "kind": "token",
        "token": {
            "id": str(token.id),
            "kind": token.kind,
            "name": token.name,
            "scopes": token.scopes,
            "destination_id": str(token.destination_id) if token.destination_id else None,
        },
        "workspace": {"id": str(token.workspace_id)},
    }


@router.post("/password")
async def change_password(
    body: ChangePasswordRequest, request: Request, session: SessionDep, principal: PrincipalDep
) -> dict[str, Any]:
    if principal.user is None:
        raise Unauthorized("log in to change a password")
    user = principal.user
    if user.password_hash and not verify_password(user.password_hash, body.current_password):
        raise Unauthorized("current password is wrong", code="invalid_credentials")
    await auth_service.set_password(
        session,
        user,
        body.new_password,
        principal.actor(),
        keep_session_token=request.cookies.get(SESSION_COOKIE),
    )
    return {"ok": True}


def _user_view(user: Any) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "has_password": bool(user.password_hash),
    }
