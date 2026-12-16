"""Shared helpers for services: slugs, ids, principals, workspace policy lookups."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.crypto import EncryptedWorkspaceKeys, WorkspaceKeyring, open_workspace_keys
from padhoc_core.db.models import ApiToken, User, Workspace, WorkspaceKeys
from padhoc_core.enums import Role, TokenKind
from padhoc_core.errors import Forbidden, NotFound, ValidationFailed

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    slug = slug[:64].strip("-")
    if not slug:
        raise ValidationFailed("could not derive a slug; provide one explicitly")
    return slug


def feed_slug(list_name: str) -> str | None:
    """The address a feed serves a list at, or None for a name without a letter or digit."""
    try:
        return slugify(list_name)
    except ValidationFailed:
        return None


def validate_slug(value: str, what: str = "slug") -> str:
    if not _SLUG_RE.match(value):
        raise ValidationFailed(f"{what} must be lowercase letters, digits and dashes: {value!r}")
    return value


def check_length(value: str | None, what: str, maximum: int) -> None:
    """Text a service stores is bounded here, not only in the REST models: the MCP tools take
    the same arguments as plain strings."""
    if value is not None and len(value) > maximum:
        raise ValidationFailed(f"{what} must be at most {maximum:,} characters")


def parse_uuid(value: str | uuid.UUID, what: str = "id") -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise NotFound(f"{what} {value!r} not found") from exc


@dataclass(slots=True)
class Principal:
    """Who is calling: a logged-in user (with a role in the workspace) or an API token."""

    user: User | None = None
    token: ApiToken | None = None
    role: Role | None = None
    ip: str | None = None

    @property
    def is_user(self) -> bool:
        return self.user is not None

    @property
    def is_token(self) -> bool:
        return self.token is not None

    @property
    def token_kind(self) -> TokenKind | None:
        return TokenKind(self.token.kind) if self.token else None

    @property
    def label(self) -> str:
        if self.user is not None:
            return self.user.email
        if self.token is not None:
            return f"{self.token.kind}:{self.token.name}"
        return "anonymous"

    def actor(self) -> Actor:
        if self.user is not None:
            return Actor.user(self.user.id, self.user.email, self.ip)
        if self.token is not None:
            return Actor.token(self.token.id, self.label, self.ip)
        return Actor.system()

    # -- authorization helpers ------------------------------------------------------------

    def require_manage(self) -> None:
        """Owners, admins and admin tokens may change configuration."""
        if self.user is not None and self.role is not None and self.role.can_manage:
            return
        if self.token is not None and self.token.kind == TokenKind.ADMIN:
            return
        raise Forbidden("this action needs an owner or admin")

    @property
    def is_approval_key(self) -> bool:
        return self.token is not None and self.token.kind == TokenKind.APPROVAL

    def require_approver(self) -> None:
        """Logged-in owners, admins and approvers decide, and so does an app's approval key for
        the person it names (ADR 0017). No other token can, and no tool does it."""
        if self.user is not None and self.role is not None and self.role.can_approve:
            return
        if self.is_approval_key:
            return
        raise Forbidden("approving needs a logged-in owner, admin or approver, or an approval key")

    def require_approval_reader(self) -> None:
        """Approvals hold exact numbers, for the person who decides: logged-in members and
        approval keys, whose app shows them to that person. Never an agent."""
        if self.is_user and self.role is not None:
            return
        if self.is_approval_key:
            return
        raise Forbidden("approvals are for logged-in members and approval keys")

    def require_agent(self) -> None:
        """Agent operations: agent tokens, admin tokens and members with any role."""
        if self.user is not None and self.role is not None:
            return
        if self.token is not None and self.token.kind in (TokenKind.AGENT, TokenKind.ADMIN):
            return
        raise Forbidden("this action needs an agent token or a workspace member")

    def require_service(self) -> ApiToken:
        if self.token is not None and self.token.kind == TokenKind.SERVICE:
            return self.token
        raise Forbidden("this action needs a service token")

    def require_member(self) -> None:
        if self.user is not None and self.role is not None:
            return
        if self.token is not None:
            return
        raise Forbidden("not a member of this workspace")

    def require_person(self) -> None:
        """Logged-in members only. No token passes, whatever its kind: what this guards holds
        exact numbers or people's details (the audit log), and every number a token reads is
        protected."""
        if self.user is not None and self.role is not None:
            return
        raise Forbidden("this is for logged-in members; tokens cannot read it")

    def require_person_or_admin(self) -> None:
        """Logged-in members and admin tokens, which manage members. Agent and service tokens
        have no business with who the members are."""
        if self.user is not None and self.role is not None:
            return
        if self.token is not None and self.token.kind == TokenKind.ADMIN:
            return
        raise Forbidden("this is for logged-in members and admin tokens")

    def allowed_source(self, source_id: uuid.UUID) -> bool:
        if self.token is None:
            return True
        allowed = self.token.scopes.get("source_ids") or []
        return not allowed or str(source_id) in allowed

    def allowed_purpose(self, purpose: str) -> bool:
        if self.token is None:
            return True
        allowed = self.token.scopes.get("purposes") or []
        return not allowed or purpose in allowed

    def may_read(self, source_id: uuid.UUID, purpose: str) -> bool:
        """Whether a token sees a snapshot, list or delivery: its source and its purpose are
        both in the token's scope, as for questions."""
        return self.allowed_source(source_id) and self.allowed_purpose(purpose)

    def allowed_destination(self, destination_id: uuid.UUID) -> bool:
        if self.token is None:
            return True
        allowed = self.token.scopes.get("destination_ids") or []
        return not allowed or str(destination_id) in allowed

    @property
    def may_carry(self) -> bool:
        """Only tokens an admin explicitly allowed may redeem delivery grants (ADR 0009)."""
        return self.token is not None and self.token.scopes.get("carry_deliveries") is True

    @property
    def max_delivery_rows(self) -> int | None:
        if self.token is None:
            return None
        value = self.token.scopes.get("max_delivery_rows")
        return int(value) if isinstance(value, int) and value > 0 else None


def scoped_idempotency_key(principal: Principal, key: str | None) -> str | None:
    """An idempotency key belongs to whoever sent it, and is stored under them: another
    token's key, guessed or read somewhere (a list's delivery key is made of ids), never
    returns, or blocks, this caller's request. Long keys are hashed to fit the column."""
    if not key:
        return None
    if principal.token is not None:
        owner = f"t:{principal.token.id}"
    elif principal.user is not None:
        owner = f"u:{principal.user.id}"
    else:
        owner = "system"
    scoped = f"{owner}:{key}"
    if len(scoped) <= 200:
        return scoped
    return f"{owner}:sha256:{hashlib.sha256(key.encode('utf-8')).hexdigest()}"


# --- workspace helpers --------------------------------------------------------------------------


async def get_workspace(session: AsyncSession, workspace_id: uuid.UUID) -> Workspace:
    workspace = await session.get(Workspace, workspace_id)
    if workspace is None or workspace.deleted_at is not None:
        raise NotFound("workspace not found")
    return workspace


async def get_keyring(
    session: AsyncSession, settings: Settings, workspace_id: uuid.UUID
) -> WorkspaceKeyring:
    keys = await session.get(WorkspaceKeys, workspace_id)
    if keys is None or keys.shredded_at is not None:
        raise NotFound("workspace keys not available")
    return open_workspace_keys(
        settings.master_key_bytes,
        str(workspace_id),
        EncryptedWorkspaceKeys(
            hmac_key_enc=keys.hmac_key_enc,
            signing_key_enc=keys.signing_key_enc,
            signing_public_key=keys.signing_public_key,
            dek_enc=keys.dek_enc,
        ),
    )


@dataclass(frozen=True, slots=True)
class WorkspacePolicy:
    default_ttl_days: int
    max_ttl_days: int
    k_anonymity: int
    audit_retention_days: int
    rate_limit_previews_per_hour: int
    rate_limit_snapshots_per_hour: int
    rate_limit_deliveries_per_hour: int
    rate_limit_proposals_per_hour: int
    default_max_rows: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "default_ttl_days": self.default_ttl_days,
            "max_ttl_days": self.max_ttl_days,
            "k_anonymity": self.k_anonymity,
            "audit_retention_days": self.audit_retention_days,
            "rate_limit_previews_per_hour": self.rate_limit_previews_per_hour,
            "rate_limit_snapshots_per_hour": self.rate_limit_snapshots_per_hour,
            "rate_limit_deliveries_per_hour": self.rate_limit_deliveries_per_hour,
            "rate_limit_proposals_per_hour": self.rate_limit_proposals_per_hour,
            "default_max_rows": self.default_max_rows,
        }


def workspace_policy(workspace: Workspace, settings: Settings) -> WorkspacePolicy:
    stored = workspace.settings or {}

    def pick(key: str, default: int) -> int:
        value = stored.get(key)
        return int(value) if isinstance(value, int) and value > 0 else default

    max_ttl = min(pick("max_ttl_days", settings.max_ttl_days), settings.max_ttl_days)
    return WorkspacePolicy(
        default_ttl_days=min(pick("default_ttl_days", settings.default_ttl_days), max_ttl),
        max_ttl_days=max_ttl,
        k_anonymity=pick("k_anonymity", settings.k_anonymity),
        audit_retention_days=pick("audit_retention_days", settings.audit_retention_days),
        rate_limit_previews_per_hour=pick(
            "rate_limit_previews_per_hour", settings.rate_limit_previews_per_hour
        ),
        rate_limit_snapshots_per_hour=pick(
            "rate_limit_snapshots_per_hour", settings.rate_limit_snapshots_per_hour
        ),
        rate_limit_deliveries_per_hour=pick(
            "rate_limit_deliveries_per_hour", settings.rate_limit_deliveries_per_hour
        ),
        rate_limit_proposals_per_hour=pick(
            "rate_limit_proposals_per_hour", settings.rate_limit_proposals_per_hour
        ),
        default_max_rows=pick("default_max_rows", settings.default_max_rows),
    )


async def next_snapshot_number(session: AsyncSession, workspace_id: uuid.UUID) -> int:
    """Per-workspace counter, incremented under a row lock inside the caller's transaction."""
    result = await session.execute(
        select(Workspace).where(Workspace.id == workspace_id).with_for_update()
    )
    workspace = result.scalar_one()
    workspace.snapshot_counter += 1
    return workspace.snapshot_counter
