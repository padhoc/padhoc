"""Notifications: an inbox that always works, plus optional forwarding to e-mail, Slack and
webhooks. A notification row is written in the same transaction as the event it reports."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit, jobs
from padhoc_core.audit import Actor
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import (
    Membership,
    Notification,
    NotificationChannel,
    NotificationPreference,
    Workspace,
)
from padhoc_core.enums import (
    CHANNEL_ONLY_TYPES,
    DEFAULT_NOTIFICATION_CHANNELS,
    ChannelType,
    NotificationType,
    Role,
)
from padhoc_core.errors import NotFound, ValidationFailed
from padhoc_core.services import outbox
from padhoc_core.services.common import slugify

RECIPIENT_ROLES = (Role.OWNER, Role.ADMIN, Role.APPROVER)


async def emit(
    session: AsyncSession,
    workspace: Workspace,
    *,
    type: NotificationType,
    title: str,
    body: str,
    link: str | None,
    snapshot_id: uuid.UUID | None = None,
    delivery_id: uuid.UUID | None = None,
    approval_id: uuid.UUID | None = None,
) -> list[Notification]:
    """Create inbox rows for every owner/admin/approver and one row per matching channel."""
    rows: list[Notification] = []
    recipients: list[uuid.UUID] = []
    if type not in CHANNEL_ONLY_TYPES:
        members = await session.execute(
            select(Membership.user_id).where(
                Membership.workspace_id == workspace.id,
                Membership.role.in_([r.value for r in RECIPIENT_ROLES]),
            )
        )
        recipients = list(members.scalars())
    for user_id in recipients:
        rows.append(
            Notification(
                workspace_id=workspace.id,
                user_id=user_id,
                type=type,
                title=title,
                body=body,
                link=link,
                snapshot_id=snapshot_id,
                delivery_id=delivery_id,
                approval_id=approval_id,
            )
        )
    channels = await session.execute(
        select(NotificationChannel).where(
            NotificationChannel.workspace_id == workspace.id, NotificationChannel.enabled.is_(True)
        )
    )
    for channel in channels.scalars():
        if channel.types and type not in channel.types:
            continue
        rows.append(
            Notification(
                workspace_id=workspace.id,
                channel_id=channel.id,
                type=type,
                title=title,
                body=body,
                link=link,
                snapshot_id=snapshot_id,
                delivery_id=delivery_id,
                approval_id=approval_id,
            )
        )
    session.add_all(rows)
    await session.flush()
    for row in rows:
        outbox.enqueue(
            session,
            jobs.FORWARD_NOTIFICATION,
            queue=jobs.QUEUE_NOTIFICATIONS,
            notification_id=str(row.id),
        )
    return rows


async def inbox(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
    limit: int = 50,
) -> list[Notification]:
    query = select(Notification).where(
        Notification.workspace_id == workspace_id, Notification.user_id == user_id
    )
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    result = await session.execute(
        query.order_by(Notification.created_at.desc()).limit(min(max(limit, 1), 200))
    )
    return list(result.scalars())


async def unread_count(session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.workspace_id == workspace_id,
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
    )
    return int(result.scalar_one())


async def mark_read(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    notification_ids: list[uuid.UUID] | None,
) -> int:
    query = select(Notification).where(
        Notification.workspace_id == workspace_id,
        Notification.user_id == user_id,
        Notification.read_at.is_(None),
    )
    if notification_ids:
        query = query.where(Notification.id.in_(notification_ids))
    result = await session.execute(query)
    count = 0
    for notification in result.scalars():
        notification.read_at = datetime.now(UTC)
        count += 1
    return count


def notification_view(notification: Notification) -> dict[str, Any]:
    return {
        "id": str(notification.id),
        "type": notification.type,
        "title": notification.title,
        "body": notification.body,
        "link": notification.link,
        "snapshot_id": str(notification.snapshot_id) if notification.snapshot_id else None,
        "delivery_id": str(notification.delivery_id) if notification.delivery_id else None,
        "approval_id": str(notification.approval_id) if notification.approval_id else None,
        "read_at": notification.read_at.isoformat() if notification.read_at else None,
        "created_at": notification.created_at.isoformat(),
    }


# --- preferences ------------------------------------------------------------------------------


async def preferences(
    session: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, list[str]]:
    result = await session.execute(
        select(NotificationPreference).where(
            NotificationPreference.workspace_id == workspace_id,
            NotificationPreference.user_id == user_id,
        )
    )
    stored = {pref.type: list(pref.channels) for pref in result.scalars()}
    return {
        t.value: stored.get(t.value, list(DEFAULT_NOTIFICATION_CHANNELS[t]))
        for t in NotificationType
        if t not in CHANNEL_ONLY_TYPES
    }


async def set_preferences(
    session: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    updates: dict[str, list[str]],
) -> dict[str, list[str]]:
    valid_types = {t.value for t in NotificationType if t not in CHANNEL_ONLY_TYPES}
    for type_name, channels in updates.items():
        if type_name not in valid_types:
            raise ValidationFailed(f"unknown notification type {type_name!r}")
        if any(channel not in ("email",) for channel in channels):
            raise ValidationFailed(
                "per-user channels are limited to 'email'; Slack and webhooks are workspace channels"
            )
        result = await session.execute(
            select(NotificationPreference).where(
                NotificationPreference.workspace_id == workspace_id,
                NotificationPreference.user_id == user_id,
                NotificationPreference.type == type_name,
            )
        )
        pref = result.scalar_one_or_none()
        if pref is None:
            session.add(
                NotificationPreference(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    type=type_name,
                    channels=list(channels),
                )
            )
        else:
            pref.channels = list(channels)
    await session.flush()
    return await preferences(session, workspace_id, user_id)


# --- channels ---------------------------------------------------------------------------------


async def list_channels(
    session: AsyncSession, workspace_id: uuid.UUID
) -> list[NotificationChannel]:
    result = await session.execute(
        select(NotificationChannel)
        .where(NotificationChannel.workspace_id == workspace_id)
        .order_by(NotificationChannel.created_at)
    )
    return list(result.scalars())


async def get_channel(
    session: AsyncSession, workspace_id: uuid.UUID, channel_id: uuid.UUID
) -> NotificationChannel:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None or channel.workspace_id != workspace_id:
        raise NotFound("channel not found")
    return channel


async def create_channel(
    session: AsyncSession,
    workspace: Workspace,
    keyring: WorkspaceKeyring,
    *,
    channel_type: str,
    name: str,
    url: str,
    secret: str | None,
    types: list[str] | None,
    actor: Actor,
) -> NotificationChannel:
    if channel_type not in (ChannelType.SLACK, ChannelType.WEBHOOK):
        raise ValidationFailed("channel type must be 'slack' or 'webhook'")
    if not url.startswith("https://"):
        raise ValidationFailed("channel URL must use https")
    valid_types = {t.value for t in NotificationType}
    for t in types or []:
        if t not in valid_types:
            raise ValidationFailed(f"unknown notification type {t!r}")
    channel = NotificationChannel(
        workspace_id=workspace.id,
        type=channel_type,
        name=name.strip() or slugify(url),
        config={},
        types=list(types or []),
    )
    session.add(channel)
    await session.flush()
    if channel_type == ChannelType.SLACK:
        # A Slack incoming-webhook URL is a credential: store it encrypted.
        channel.secret_enc = keyring.encrypt_secret(url, f"channel:{channel.id}")
        channel.config = {"url_hint": url[:40] + "…"}
    else:
        channel.config = {"url": url}
        channel.secret_enc = (
            keyring.encrypt_secret(secret or "", f"channel:{channel.id}") if secret else None
        )
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="channel.created",
        object_type="channel",
        object_id=channel.id,
        details={"type": channel_type, "name": channel.name},
    )
    return channel


async def delete_channel(session: AsyncSession, channel: NotificationChannel, actor: Actor) -> None:
    await session.delete(channel)
    audit.record(
        session,
        workspace_id=channel.workspace_id,
        actor=actor,
        action="channel.deleted",
        object_type="channel",
        object_id=channel.id,
    )


def channel_view(channel: NotificationChannel) -> dict[str, Any]:
    return {
        "id": str(channel.id),
        "type": channel.type,
        "name": channel.name,
        "config": channel.config,
        "types": channel.types,
        "enabled": channel.enabled,
        "created_at": channel.created_at.isoformat(),
    }
