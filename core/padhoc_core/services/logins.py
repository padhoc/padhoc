"""Signing in with a password. Anyone can try, so every attempt costs the same, off the event
loop (``crypto.verify_password_async``), and an account takes a limited number of wrong
passwords before password sign-in pauses for it. Signing in with an e-mailed link still works
then: whoever runs into the pause without knowing why gets in, and whoever guesses does not.

The answer is the same for every refusal: wrong password, unknown address, an account without a
password and a paused one all read alike and take as long, so the answer never says which
addresses have an account."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import verify_password_async
from padhoc_core.db.models import User
from padhoc_core.errors import Unauthorized
from padhoc_core.services.auth import create_session, get_user_by_email

FAILED_LOGIN_LIMIT = 10
FAILED_LOGIN_WINDOW = timedelta(minutes=15)
FAILED = "login.failed"
REFUSED = (
    "invalid e-mail or password. After "
    f"{FAILED_LOGIN_LIMIT} wrong passwords in {int(FAILED_LOGIN_WINDOW.total_seconds() // 60)} "
    "minutes, password sign-in pauses for the account; an e-mailed sign-in link still works"
)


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
    account = user if user is not None and user.is_active and user.password_hash else None
    paused = account is not None and await _recent_failures(session, account) >= FAILED_LOGIN_LIMIT
    checked = account.password_hash if account is not None and not paused else None
    if not await verify_password_async(checked, password) or account is None:
        if account is not None:
            await _record_failure(session, account, ip, paused=paused)
        raise Unauthorized(REFUSED, code="invalid_credentials")
    token = await create_session(session, settings, account, ip=ip, user_agent=user_agent)
    audit.record(
        session,
        workspace_id=None,
        actor=Actor.user(account.id, account.email, ip),
        action="login.password",
    )
    return account, token


async def _recent_failures(session: AsyncSession, user: User) -> int:
    return await audit.count_recent_actions(
        session, actor_id=str(user.id), action=FAILED, window=FAILED_LOGIN_WINDOW
    )


async def _record_failure(
    session: AsyncSession, user: User, ip: str | None, *, paused: bool
) -> None:
    """In a transaction of its own: the request's rolls back with the refusal, and with it the
    record that counts towards the pause and shows the owner someone tried."""
    async with AsyncSession(bind=session.bind, expire_on_commit=False) as own:
        audit.record(
            own,
            workspace_id=None,
            actor=Actor.user(user.id, user.email, ip),
            action=FAILED,
            object_type="user",
            object_id=user.id,
            details={"paused": True} if paused else {},
        )
        await own.commit()
