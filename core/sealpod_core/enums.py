"""String enums stored as plain text columns (no database enums, so migrations stay trivial)."""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    APPROVER = "approver"
    VIEWER = "viewer"

    @property
    def can_manage(self) -> bool:
        return self in (Role.OWNER, Role.ADMIN)

    @property
    def can_approve(self) -> bool:
        return self in (Role.OWNER, Role.ADMIN, Role.APPROVER)


class TokenKind(StrEnum):
    AGENT = "agent"
    SERVICE = "service"
    ADMIN = "admin"


class SnapshotStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SEALED = "sealed"
    FAILED = "failed"
    EXPIRED = "expired"


class DeliveryStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    QUEUED = "queued"
    DELIVERING = "delivering"
    DELIVERED = "delivered"
    FAILED = "failed"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    SUPERSEDED = "superseded"


class DestinationType(StrEnum):
    BREVO = "brevo"
    RESEND = "resend"
    S3 = "s3"
    PULL = "pull"


class ChannelType(StrEnum):
    SLACK = "slack"
    WEBHOOK = "webhook"


class NotificationType(StrEnum):
    APPROVAL_REQUESTED = "approval_requested"
    DELIVERY_DELIVERED = "delivery_delivered"
    DELIVERY_FAILED = "delivery_failed"
    SNAPSHOT_FAILED = "snapshot_failed"
    SNAPSHOT_EXPIRING = "snapshot_expiring"
    DELETION_REQUEST_COMPLETED = "deletion_request_completed"


DEFAULT_NOTIFICATION_CHANNELS: dict[str, list[str]] = {
    NotificationType.APPROVAL_REQUESTED: ["email"],
    NotificationType.DELIVERY_FAILED: ["email"],
    NotificationType.SNAPSHOT_FAILED: [],
    NotificationType.DELIVERY_DELIVERED: [],
    NotificationType.SNAPSHOT_EXPIRING: [],
    NotificationType.DELETION_REQUEST_COMPLETED: [],
}


class ActorType(StrEnum):
    USER = "user"
    TOKEN = "token"  # noqa: S105 - an actor type, not a secret
    SYSTEM = "system"
