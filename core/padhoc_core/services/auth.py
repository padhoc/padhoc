"""Users, sessions, setup link, magic links and API token resolution."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import (
    generate_api_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from padhoc_core.db.models import ApiToken, MagicLink, Membership, Session, SetupToken, User
from padhoc_core.enums import ActorType, Role, TokenKind
from padhoc_core.errors import Conflict, NotFound, Unauthorized, ValidationFailed

log = logging.getLogger("padhoc.auth")

MIN_PASSWORD_LENGTH = 10


def _now() -> datetime:
    return datetime.now(UTC)


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    if "@" not in value or "." not in value.rsplit("@", 1)[1]:
        raise ValidationFailed("invalid e-mail address")
    return value


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationFailed(f"password must be at least {MIN_PASSWORD_LENGTH} characters")


# --- users ------------------------------------------------------------------------------------


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    result = await session.execute(select(User).where(User.email == normalize_email(email)))
    return result.scalar_one_or_none()


async def create_user(
    session: AsyncSession,
    *,
    email: str,
    name: str,
    password: str | None,
    actor: Actor,
    provisioned_by: uuid.UUID | None = None,
) -> User:
    email = normalize_email(email)
    if await get_user_by_email(session, email) is not None:
        raise Conflict("a user with this e-mail exists")
    if password is not None:
        validate_password(password)
    user = User(
        email=email,
        name=name.strip() or email,
        password_hash=hash_password(password) if password else None,
        provisioned_by_workspace_id=provisioned_by,
    )
    session.add(user)
    await session.flush()
    audit.record(
        session,
        workspace_id=None,
        actor=actor,
        action="user.created",
        object_type="user",
        object_id=user.id,
        details={"email": email},
    )
    return user


def check_attachable(user: User, workspace_id: uuid.UUID) -> None:
    """Whether another workspace may add an account that exists already. One that a manager
    of some other workspace made, with a password of the manager's choosing, may belong to
    anyone: any account can create a workspace and make accounts there for addresses that
    have none yet, then inherit the role another workspace later gives that address. It is
    attached once its owner has signed in with an e-mailed link."""
    provisioned = user.provisioned_by_workspace_id
    if provisioned is None or provisioned == workspace_id or user.email_verified_at is not None:
        return
    raise Conflict(
        "this address has an account another workspace made, and its owner has not confirmed "
        "it yet: they sign in once with an e-mailed link, or an operator adds them",
        code="account_unconfirmed",
    )


async def set_password(
    session: AsyncSession,
    user: User,
    password: str,
    actor: Actor,
    *,
    keep_session_token: str | None = None,
) -> None:
    """Set a new password and end every way in that the old one opened: other sessions and
    sign-in links not used yet. Whoever changes a password expects that to lock out someone who
    had the old one. ``keep_session_token`` is the caller's own session, which stays."""
    validate_password(password)
    user.password_hash = hash_password(password)
    ended = delete(Session).where(Session.user_id == user.id)
    if keep_session_token is not None:
        ended = ended.where(Session.token_hash != hash_token(keep_session_token))
    await session.execute(ended)
    await session.execute(
        update(MagicLink)
        .where(MagicLink.user_id == user.id, MagicLink.used_at.is_(None))
        .values(used_at=_now())
    )
    audit.record(
        session,
        workspace_id=None,
        actor=actor,
        action="user.password_changed",
        object_type="user",
        object_id=user.id,
    )


async def count_users(session: AsyncSession) -> int:
    from sqlalchemy import func

    result = await session.execute(select(func.count()).select_from(User))
    return int(result.scalar_one())


# --- setup link -------------------------------------------------------------------------------


async def ensure_setup_token(session: AsyncSession, settings: Settings) -> str | None:
    """When no user exists, make sure a valid one-time setup token exists and return it (once).

    The token is returned only when freshly created, so it appears in the logs exactly once.
    """
    if await count_users(session) > 0:
        return None
    result = await session.execute(
        select(SetupToken).where(SetupToken.used_at.is_(None), SetupToken.expires_at > _now())
    )
    if result.first() is not None:
        return None
    token, token_hash = generate_opaque_token()
    session.add(
        SetupToken(
            token_hash=token_hash,
            expires_at=_now() + timedelta(hours=settings.setup_token_ttl_hours),
        )
    )
    return token


async def consume_setup_token(session: AsyncSession, token: str) -> SetupToken:
    result = await session.execute(
        select(SetupToken).where(SetupToken.token_hash == hash_token(token))
    )
    setup = result.scalar_one_or_none()
    if setup is None or setup.used_at is not None or setup.expires_at < _now():
        raise Unauthorized("setup link is invalid or expired", code="invalid_setup_token")
    if await count_users(session) > 0:
        raise Conflict("setup already completed")
    setup.used_at = _now()
    return setup


# --- sessions ---------------------------------------------------------------------------------


async def login_with_password(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
) -> tuple[User, str]:
    user = await get_user_by_email(session, email)
    if (
        user is None
        or not user.is_active
        or not user.password_hash
        or not verify_password(user.password_hash, password)
    ):
        audit.record(
            session,
            workspace_id=None,
            actor=Actor(type=ActorType.USER, id=None, label=email.lower(), ip=ip),
            action="login.failed",
        )
        raise Unauthorized("invalid e-mail or password", code="invalid_credentials")
    token = await create_session(session, settings, user, ip=ip, user_agent=user_agent)
    audit.record(
        session,
        workspace_id=None,
        actor=Actor.user(user.id, user.email, ip),
        action="login.password",
    )
    return user, token


async def create_session(
    session: AsyncSession, settings: Settings, user: User, *, ip: str | None, user_agent: str | None
) -> str:
    token, token_hash = generate_opaque_token()
    session.add(
        Session(
            token_hash=token_hash,
            user_id=user.id,
            expires_at=_now() + timedelta(hours=settings.session_ttl_hours),
            ip=ip,
            user_agent=(user_agent or "")[:500] or None,
        )
    )
    return token


async def resolve_session(session: AsyncSession, token: str) -> User | None:
    result = await session.execute(
        select(User, Session)
        .join(Session, Session.user_id == User.id)
        .where(Session.token_hash == hash_token(token))
    )
    row = result.first()
    if row is None:
        return None
    user, web_session = row
    if web_session.expires_at < _now() or not user.is_active:
        return None
    if (_now() - web_session.last_seen_at) > timedelta(minutes=5):
        web_session.last_seen_at = _now()
    return user


async def logout(session: AsyncSession, token: str) -> None:
    result = await session.execute(select(Session).where(Session.token_hash == hash_token(token)))
    web_session = result.scalar_one_or_none()
    if web_session is not None:
        await session.delete(web_session)


# --- magic links ------------------------------------------------------------------------------


# A sign-in link is e-mailed at most once a minute and five times an hour per account.
MAGIC_LINK_COOLDOWN = timedelta(minutes=1)
MAGIC_LINKS_PER_HOUR = 5


async def request_magic_link(session: AsyncSession, email: str, ip: str | None) -> None:
    """Queue a sign-in link for an active account; nothing for an unknown address. Nothing is
    sent while the request waits, so a known and an unknown address answer alike and as fast,
    and an outage of the mail provider shows in neither. One link per account waits at a time
    (queueing lock); the worker makes it, so its token never sits in the job queue."""
    from padhoc_core.jobs import QUEUE_NOTIFICATIONS, SEND_MAGIC_LINK
    from padhoc_core.services import outbox

    user = await get_user_by_email(session, email)
    if user is None or not user.is_active:
        return
    outbox.enqueue(
        session,
        SEND_MAGIC_LINK,
        queue=QUEUE_NOTIFICATIONS,
        queueing_lock=f"magic-link:{user.id}",
        user_id=str(user.id),
        ip=ip,
    )


async def issue_magic_link(session: AsyncSession, settings: Settings, user: User) -> str | None:
    """A new link, unless the account got one in the last minute or five in the last hour."""
    now = _now()
    recent = await session.execute(
        select(MagicLink.created_at).where(
            MagicLink.user_id == user.id, MagicLink.created_at >= now - timedelta(hours=1)
        )
    )
    times = list(recent.scalars())
    if len(times) >= MAGIC_LINKS_PER_HOUR or any(t >= now - MAGIC_LINK_COOLDOWN for t in times):
        return None
    return await create_magic_link(session, settings, user)


async def create_magic_link(session: AsyncSession, settings: Settings, user: User) -> str:
    token, token_hash = generate_opaque_token()
    session.add(
        MagicLink(
            token_hash=token_hash,
            user_id=user.id,
            expires_at=_now() + timedelta(minutes=settings.magic_link_ttl_minutes),
        )
    )
    return token


async def consume_magic_link(
    session: AsyncSession, settings: Settings, token: str, *, ip: str | None, user_agent: str | None
) -> tuple[User, str]:
    result = await session.execute(
        select(MagicLink).where(MagicLink.token_hash == hash_token(token))
    )
    link = result.scalar_one_or_none()
    if link is None or link.used_at is not None or link.expires_at < _now():
        raise Unauthorized("magic link is invalid or expired", code="invalid_magic_link")
    link.used_at = _now()
    user = await session.get(User, link.user_id)
    if user is None or not user.is_active:
        raise Unauthorized("user is not active")
    if user.email_verified_at is None:
        # The link reached them: the address is theirs. A password a manager chose for the
        # account, and the sessions it opened, may be someone else's: both end here.
        user.email_verified_at = _now()
        if user.provisioned_by_workspace_id is not None:
            user.password_hash = None
            await session.execute(delete(Session).where(Session.user_id == user.id))
            audit.record(
                session,
                workspace_id=None,
                actor=Actor.user(user.id, user.email, ip),
                action="user.confirmed",
                object_type="user",
                object_id=user.id,
            )
    session_token = await create_session(session, settings, user, ip=ip, user_agent=user_agent)
    audit.record(
        session,
        workspace_id=None,
        actor=Actor.user(user.id, user.email, ip),
        action="login.magic_link",
    )
    return user, session_token


# --- API tokens -------------------------------------------------------------------------------


# New tokens start with ph_; sp_ tokens were issued before the rename to Padhoc and stay valid.
API_TOKEN_PREFIXES = ("ph_", "sp_")


async def resolve_api_token(session: AsyncSession, token: str) -> ApiToken | None:
    if not token.startswith(API_TOKEN_PREFIXES):
        return None
    result = await session.execute(select(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    api_token = result.scalar_one_or_none()
    if api_token is None or api_token.revoked_at is not None:
        return None
    if api_token.expires_at is not None and api_token.expires_at < _now():
        return None
    if api_token.last_used_at is None or (_now() - api_token.last_used_at) > timedelta(minutes=1):
        api_token.last_used_at = _now()
    return api_token


async def create_api_token(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    kind: TokenKind,
    name: str,
    source_ids: list[uuid.UUID] | None,
    purposes: list[str] | None,
    destination_id: uuid.UUID | None,
    expires_at: datetime | None,
    created_by: User | None,
    actor: Actor,
    destination_ids: list[uuid.UUID] | None = None,
    carry_deliveries: bool = False,
    max_delivery_rows: int | None = None,
) -> tuple[ApiToken, str]:
    if kind == TokenKind.SERVICE and destination_id is None:
        raise ValidationFailed("a service token must be bound to a destination")
    if kind != TokenKind.SERVICE and destination_id is not None:
        raise ValidationFailed("only service tokens are bound to a destination")
    if kind == TokenKind.SERVICE and (destination_ids or carry_deliveries or max_delivery_rows):
        raise ValidationFailed("delivery scopes apply to agent and admin tokens")
    if max_delivery_rows is not None and max_delivery_rows < 1:
        raise ValidationFailed("max_delivery_rows must be at least 1")
    token, token_hash, prefix = generate_api_token(kind)
    scopes: dict[str, Any] = {}
    if source_ids:
        scopes["source_ids"] = [str(source_id) for source_id in source_ids]
    if purposes:
        scopes["purposes"] = list(purposes)
    if destination_ids:
        scopes["destination_ids"] = [str(destination) for destination in destination_ids]
    if carry_deliveries:
        scopes["carry_deliveries"] = True
    if max_delivery_rows is not None:
        scopes["max_delivery_rows"] = max_delivery_rows
    api_token = ApiToken(
        workspace_id=workspace_id,
        kind=kind,
        name=name.strip() or kind,
        token_hash=token_hash,
        prefix=prefix,
        scopes=scopes,
        destination_id=destination_id,
        created_by_user_id=created_by.id if created_by else None,
        expires_at=expires_at,
    )
    session.add(api_token)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace_id,
        actor=actor,
        action="token.created",
        object_type="token",
        object_id=api_token.id,
        details={"kind": kind, "name": api_token.name, "scopes": scopes},
    )
    return api_token, token


async def list_api_tokens(session: AsyncSession, workspace_id: uuid.UUID) -> list[ApiToken]:
    result = await session.execute(
        select(ApiToken)
        .where(ApiToken.workspace_id == workspace_id)
        .order_by(ApiToken.created_at.desc())
    )
    return list(result.scalars())


async def revoke_api_token(
    session: AsyncSession, workspace_id: uuid.UUID, token_id: uuid.UUID, actor: Actor
) -> ApiToken:
    api_token = await session.get(ApiToken, token_id)
    if api_token is None or api_token.workspace_id != workspace_id:
        raise NotFound("token not found")
    if api_token.revoked_at is None:
        api_token.revoked_at = _now()
        audit.record(
            session,
            workspace_id=workspace_id,
            actor=actor,
            action="token.revoked",
            object_type="token",
            object_id=token_id,
        )
    return api_token


async def user_role_in(session: AsyncSession, user: User, workspace_id: uuid.UUID) -> Role | None:
    membership = await session.get(Membership, (workspace_id, user.id))
    return Role(membership.role) if membership else None
