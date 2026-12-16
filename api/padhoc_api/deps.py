"""FastAPI dependencies: database session, principal resolution, workspace scoping, CSRF."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.config import Settings, get_settings
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import Workspace
from padhoc_core.errors import Forbidden, Unauthorized
from padhoc_core.services import auth as auth_service
from padhoc_core.services import outbox
from padhoc_core.services.common import (
    Principal,
    WorkspacePolicy,
    get_keyring,
    get_workspace,
    workspace_policy,
)
from padhoc_core.storage import Storage

SESSION_COOKIE = "padhoc_session"
MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def settings_dep() -> Settings:
    return get_settings()


SettingsDep = Annotated[Settings, Depends(settings_dep)]


async def db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request. Commits on success, rolls back on error, then flushes the outbox."""
    database = request.app.state.database
    async with database.session() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        else:
            await session.commit()
            await outbox.flush(session, request.app.state.jobs)


# scope="function": commit before the response is sent. With the default request scope FastAPI
# sends the response first, so a client could read back a row that was not committed yet (or
# never would be).
SessionDep = Annotated[AsyncSession, Depends(db_session, scope="function")]


def storage_dep(request: Request) -> Storage:
    return request.app.state.storage  # type: ignore[no-any-return]


StorageDep = Annotated[Storage, Depends(storage_dep)]


def client_ip(request: Request) -> str | None:
    """The address the audit log and sessions record: the connection's, which
    ``PADHOC_CLIENT_IP_HEADER`` sets from the edge. Never a header the client sends itself."""
    return request.client.host[:64] if request.client else None


async def current_principal(
    request: Request,
    session: SessionDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Principal:
    """Bearer token first, then the session cookie. Raises 401 when neither works."""
    ip = client_ip(request)
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        api_token = await auth_service.resolve_api_token(session, token)
        if api_token is None:
            raise Unauthorized("invalid or revoked token", code="invalid_token")
        return Principal(token=api_token, ip=ip)
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        user = await auth_service.resolve_session(session, cookie)
        if user is None:
            raise Unauthorized("session expired; log in again", code="session_expired")
        if request.method in MUTATING:
            _check_csrf(request)
        return Principal(user=user, ip=ip)
    raise Unauthorized("authentication required", code="unauthenticated")


def _check_csrf(request: Request) -> None:
    """Cookie-authenticated mutations must look like they come from the console, which sends
    ``application/json`` on every one, with or without a body. A browser sends that content
    type to another origin only after a CORS preflight, which Padhoc answers only for the
    origins it is configured for. SameSite=Lax keeps the cookie off cross-site requests; this
    also covers same-site origins (a sibling subdomain, another localhost port).

    A POST needs the JSON content type even without a body: a bodiless ``fetch`` in no-cors
    mode or ``navigator.sendBeacon`` is a simple request with no preflight. PUT, PATCH and
    DELETE always get a preflight from another origin, so a bodiless one may go without."""
    content_type = request.headers.get("content-type", "")
    if content_type.startswith("application/json"):
        return
    has_body = (
        request.headers.get("content-length", "0") not in ("", "0")
        or "transfer-encoding" in request.headers
    )
    if request.method != "POST" and not content_type and not has_body:
        return
    raise Forbidden("cookie-authenticated requests must send application/json", code="csrf")


PrincipalDep = Annotated[Principal, Depends(current_principal)]


@dataclass(slots=True)
class WorkspaceContext:
    workspace: Workspace
    principal: Principal
    policy: WorkspacePolicy
    settings: Settings
    _session: AsyncSession
    _keyring: WorkspaceKeyring | None = None

    async def keyring(self) -> WorkspaceKeyring:
        if self._keyring is None:
            self._keyring = await get_keyring(self._session, self.settings, self.workspace.id)
        return self._keyring


async def approval_context(
    workspace_id: uuid.UUID, session: SessionDep, principal: PrincipalDep, settings: SettingsDep
) -> WorkspaceContext:
    """A workspace for members and every token of it, approval keys included. Only the approval
    routes use it: everywhere else ``workspace_context`` refuses those keys."""
    workspace = await get_workspace(session, workspace_id)
    if principal.token is not None:
        if principal.token.workspace_id != workspace.id:
            raise Forbidden("token belongs to another workspace")
    elif principal.user is not None:
        role = await auth_service.user_role_in(session, principal.user, workspace.id)
        if role is None:
            raise Forbidden("not a member of this workspace")
        principal.role = role
    return WorkspaceContext(
        workspace=workspace,
        principal=principal,
        policy=workspace_policy(workspace, settings),
        settings=settings,
        _session=session,
    )


ApprovalWorkspaceDep = Annotated[WorkspaceContext, Depends(approval_context)]


async def workspace_context(ctx: ApprovalWorkspaceDep) -> WorkspaceContext:
    """The workspace for every other route. An approval key decides on requests and reads
    nothing else (ADR 0017), so a new route is closed to it without having to think of it."""
    if ctx.principal.is_approval_key:
        raise Forbidden("an approval key only reads and decides approval requests")
    return ctx


WorkspaceDep = Annotated[WorkspaceContext, Depends(workspace_context)]


def idempotency_key(
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> str | None:
    if idempotency_key is not None and len(idempotency_key) > 200:
        raise Forbidden("Idempotency-Key is too long")
    return idempotency_key


IdempotencyDep = Annotated[str | None, Depends(idempotency_key)]
