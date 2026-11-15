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
    RENDERING = "rendering"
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
    AGENT = "agent"
    FEED = "feed"


class DestinationState(StrEnum):
    """An agent may propose a destination; it does nothing until an admin activates it."""

    ACTIVE = "active"
    PROPOSED = "proposed"
    DECLINED = "declined"


class Platform(StrEnum):
    """Platforms an agent-carried destination can name. ``other`` gets a plain CSV."""

    META = "meta"
    GOOGLE = "google"
    KLAVIYO = "klaviyo"
    ACTIVECAMPAIGN = "activecampaign"
    LINKEDIN = "linkedin"
    TIKTOK = "tiktok"
    OTHER = "other"


class RenditionStatus(StrEnum):
    RENDERING = "rendering"
    SEALED = "sealed"
    FAILED = "failed"
    SUPERSEDED = "superseded"


class GrantKind(StrEnum):
    PULL = "pull"
    CARRY = "carry"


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
    DESTINATION_PROPOSED = "destination_proposed"
    SEGMENT_PROPOSED = "segment_proposed"
    RULE_APPROVALS_DIGEST = "rule_approvals_digest"


DEFAULT_NOTIFICATION_CHANNELS: dict[str, list[str]] = {
    NotificationType.APPROVAL_REQUESTED: ["email"],
    NotificationType.DESTINATION_PROPOSED: ["email"],
    NotificationType.SEGMENT_PROPOSED: ["email"],
    NotificationType.RULE_APPROVALS_DIGEST: ["email"],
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
