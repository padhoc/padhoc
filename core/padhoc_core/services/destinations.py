"""Destinations: where snapshots may go. Only an admin activates them; an agent can pick one by
name or propose one that does nothing until then. This is the main protection against
exfiltration through prompt injection. ``agent`` destinations name a platform and account that
the agent delivers into with its own credentials (ADR 0009); Padhoc stores none for them."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit, renditions
from padhoc_core.audit import Actor
from padhoc_core.crypto import WorkspaceKeyring, generate_opaque_token
from padhoc_core.db.models import Destination, Snapshot, Workspace
from padhoc_core.definitions import leaving_columns, row_file
from padhoc_core.enums import DestinationState, DestinationType
from padhoc_core.errors import Conflict, NotFound, ValidationFailed
from padhoc_core.services import approval_rules
from padhoc_core.services.common import slugify, validate_slug

DEFAULT_ACCEPTED: dict[str, list[str]] = {
    DestinationType.BREVO: ["email"],
    DestinationType.RESEND: ["email"],
    DestinationType.S3: ["email", "phone", "id"],
    DestinationType.PULL: ["email", "phone", "id"],
    DestinationType.FEED: ["email", "phone", "id"],
}
PlatformName = Literal["meta", "google", "klaviyo", "activecampaign", "linkedin", "tiktok", "other"]
RecipeName = Literal["plain_csv", "meta_hashed_csv", "google_hashed_csv", "sha256_csv"]


class BrevoConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    folder_id: int | None = Field(default=None, description="Brevo folder for new lists")
    list_id: int | None = Field(
        default=None,
        description="Existing list to add contacts to (instead of a new list per snapshot)",
    )
    update_existing_contacts: bool = True
    api_base: str = "https://api.brevo.com/v3"


class BrevoCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str


class ResendConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    audience_id: str
    api_base: str = "https://api.resend.com"


class ResendCredentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    api_key: str


class S3Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bucket: str
    endpoint: str
    region: str = "us-east-1"
    prefix: str = "padhoc/"
    path_style: bool = False
    format: Literal["parquet", "csv"] = "parquet"


class S3Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_key: str
    secret_key: str


class PullConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = ""


class FeedConfig(BaseModel):
    """A stable address a platform pulls on its own schedule (ADR 0011). It serves the latest
    approved CSV per list name; the secret in the address is shown to the admin once."""

    model_config = ConfigDict(extra="forbid")
    description: str = Field(default="", max_length=1000)


class AgentConfig(BaseModel):
    """A platform account an agent delivers into with credentials that live in its runtime."""

    model_config = ConfigDict(extra="forbid")
    platform: PlatformName
    account: str = Field(
        min_length=1,
        max_length=200,
        description="Ad account, list or audience the agent delivers into",
    )
    recipe: RecipeName | None = Field(
        default=None, description="Format of the file; defaults to the platform's own"
    )
    hash_header: str | None = Field(default=None, max_length=64)
    notes: str = Field(default="", max_length=1000)


CONFIG_MODELS: dict[str, type[BaseModel]] = {
    DestinationType.BREVO: BrevoConfig,
    DestinationType.RESEND: ResendConfig,
    DestinationType.S3: S3Config,
    DestinationType.PULL: PullConfig,
    DestinationType.AGENT: AgentConfig,
    DestinationType.FEED: FeedConfig,
}
CREDENTIAL_MODELS: dict[str, type[BaseModel] | None] = {
    DestinationType.BREVO: BrevoCredentials,
    DestinationType.RESEND: ResendCredentials,
    DestinationType.S3: S3Credentials,
    DestinationType.PULL: None,
    DestinationType.AGENT: None,
    DestinationType.FEED: None,
}


def default_accepted(dest_type: str, config: dict[str, Any]) -> list[str]:
    if dest_type == DestinationType.AGENT:
        return list(renditions.PLATFORM_KEY_TYPES[str(config["platform"])])
    return list(DEFAULT_ACCEPTED[DestinationType(dest_type)])


def validate_config(dest_type: str, config: dict[str, Any]) -> dict[str, Any]:
    model = CONFIG_MODELS.get(dest_type)
    if model is None:
        raise ValidationFailed(
            f"unknown destination type {dest_type!r}; supported: {sorted(CONFIG_MODELS)}"
        )
    try:
        return model.model_validate(config).model_dump()
    except ValidationError as exc:
        raise ValidationFailed(
            f"invalid {dest_type} config: {exc.errors()[0]['msg']}", details=exc.errors()
        ) from exc


def validate_credentials(
    dest_type: str, credentials: dict[str, Any] | None
) -> dict[str, Any] | None:
    model = CREDENTIAL_MODELS.get(dest_type)
    if model is None:
        if credentials:
            raise ValidationFailed(f"{dest_type} destinations take no credentials")
        return None
    if not credentials:
        raise ValidationFailed(f"{dest_type} destinations need credentials")
    try:
        return model.model_validate(credentials).model_dump()
    except ValidationError as exc:
        raise ValidationFailed(
            f"invalid {dest_type} credentials: {exc.errors()[0]['msg']}"
        ) from exc


def validate_rules(
    rules: list[dict[str, Any]] | None, previous: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    return approval_rules.normalize_rules(rules, previous)


async def list_destinations(
    session: AsyncSession, workspace_id: uuid.UUID, *, enabled_only: bool = False
) -> list[Destination]:
    query = select(Destination).where(Destination.workspace_id == workspace_id)
    if enabled_only:
        query = query.where(Destination.enabled.is_(True))
    result = await session.execute(query.order_by(Destination.name))
    return list(result.scalars())


async def get_destination(
    session: AsyncSession, workspace_id: uuid.UUID, ref: str | uuid.UUID
) -> Destination:
    destination: Destination | None = None
    try:
        destination = await session.get(Destination, uuid.UUID(str(ref)))
    except ValueError:
        destination = None
    if destination is None:
        result = await session.execute(
            select(Destination).where(
                Destination.workspace_id == workspace_id, Destination.slug == str(ref)
            )
        )
        destination = result.scalar_one_or_none()
    if destination is None or destination.workspace_id != workspace_id:
        raise NotFound(f"destination {ref!r} not found", code="unknown_destination")
    return destination


def encrypt_credentials(
    keyring: WorkspaceKeyring, destination_id: uuid.UUID, credentials: dict[str, Any] | None
) -> str | None:
    if credentials is None:
        return None
    return keyring.encrypt_secret(json.dumps(credentials), f"destination:{destination_id}")


def decrypt_credentials(keyring: WorkspaceKeyring, destination: Destination) -> dict[str, Any]:
    if not destination.credentials_enc:
        return {}
    return dict(
        json.loads(
            keyring.decrypt_secret(destination.credentials_enc, f"destination:{destination.id}")
        )
    )


async def create_destination(
    session: AsyncSession,
    workspace: Workspace,
    keyring: WorkspaceKeyring,
    *,
    name: str,
    slug: str | None,
    dest_type: str,
    config: dict[str, Any],
    credentials: dict[str, Any] | None,
    accepted_key_types: list[str] | None,
    attribute_mapping: dict[str, str] | None,
    auto_approve: list[dict[str, Any]] | None,
    actor: Actor,
) -> Destination:
    slug = validate_slug(slug) if slug else slugify(name)
    existing = await session.execute(
        select(Destination).where(
            Destination.workspace_id == workspace.id, Destination.slug == slug
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise Conflict(f"destination {slug!r} exists")
    clean_config = validate_config(dest_type, config)
    clean_credentials = validate_credentials(dest_type, credentials)
    accepted = accepted_key_types or default_accepted(dest_type, clean_config)
    destination = Destination(
        workspace_id=workspace.id,
        slug=slug,
        name=name.strip(),
        type=dest_type,
        config=clean_config,
        accepted_key_types=accepted,
        attribute_mapping=dict(attribute_mapping or {}),
        auto_approve=validate_rules(auto_approve),
    )
    session.add(destination)
    await session.flush()
    destination.credentials_enc = encrypt_credentials(keyring, destination.id, clean_credentials)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="destination.created",
        object_type="destination",
        object_id=destination.id,
        details={"slug": slug, "type": dest_type, "auto_approve": destination.auto_approve},
    )
    return destination


# Config fields that say where a destination's credentials are sent.
_CREDENTIAL_ENDPOINTS: dict[str, tuple[str, ...]] = {
    "brevo": ("api_base",),
    "resend": ("api_base",),
    "s3": ("endpoint",),
}


async def update_destination(
    session: AsyncSession,
    destination: Destination,
    keyring: WorkspaceKeyring,
    *,
    name: str | None,
    config: dict[str, Any] | None,
    credentials: dict[str, Any] | None,
    accepted_key_types: list[str] | None,
    attribute_mapping: dict[str, str] | None,
    auto_approve: list[dict[str, Any]] | None,
    enabled: bool | None,
    actor: Actor,
) -> Destination:
    changes: dict[str, Any] = {}
    if name is not None:
        destination.name = name.strip()
        changes["name"] = destination.name
    if config is not None:
        validated = validate_config(destination.type, config)
        current = validate_config(destination.type, dict(destination.config or {}))
        moved = [
            name
            for name in _CREDENTIAL_ENDPOINTS.get(destination.type, ())
            if validated.get(name) != current.get(name)
        ]
        if moved and credentials is None and destination.credentials_enc is not None:
            # Credentials are write-only: the stored key may not follow a new address unless
            # whoever moves the destination gives it again.
            raise ValidationFailed(
                f"changing {', '.join(moved)} needs the credentials again: they are sent there",
                details={"fields": moved},
            )
        destination.config = validated
        changes["config"] = destination.config
    if credentials is not None:
        destination.credentials_enc = encrypt_credentials(
            keyring, destination.id, validate_credentials(destination.type, credentials)
        )
        changes["credentials"] = "rotated"
    if accepted_key_types is not None:
        destination.accepted_key_types = accepted_key_types
        changes["accepted_key_types"] = accepted_key_types
    if attribute_mapping is not None:
        destination.attribute_mapping = dict(attribute_mapping)
        changes["attribute_mapping"] = attribute_mapping
    if auto_approve is not None:
        before = list(destination.auto_approve or [])
        destination.auto_approve = validate_rules(auto_approve, before)
        if destination.auto_approve != before:
            changes["auto_approve"] = {"before": before, "after": destination.auto_approve}
    if enabled is not None:
        destination.enabled = enabled
        changes["enabled"] = enabled
    audit.record(
        session,
        workspace_id=destination.workspace_id,
        actor=actor,
        action="destination.updated",
        object_type="destination",
        object_id=destination.id,
        details=changes,
    )
    return destination


def issue_feed_secret(session: AsyncSession, destination: Destination, actor: Actor) -> str:
    """A new secret for a feed's address; the old address stops working. Only the hash is
    stored, so the caller shows the secret once."""
    if destination.type != DestinationType.FEED:
        raise ValidationFailed("only feed destinations have an address", code="not_a_feed")
    secret, destination.feed_secret_hash = generate_opaque_token(32)
    audit.record(
        session,
        workspace_id=destination.workspace_id,
        actor=actor,
        action="destination.feed_secret_issued",
        object_type="destination",
        object_id=destination.id,
        details={"slug": destination.slug},
    )
    return secret


def feed_address(base_url: str, secret: str) -> str:
    """Where a platform fetches a list: append ``/<list-slug>.csv``."""
    return f"{base_url.rstrip('/')}/api/v1/feeds/{secret}"


def recipe_for(destination: Destination, snapshot: Snapshot) -> renditions.Recipe | None:
    """How this destination renders this snapshot, or ``None`` when the Parquet files leave as-is."""
    return renditions.recipe_for(
        dest_type=destination.type,
        config=destination.config or {},
        attribute_mapping=dict(destination.attribute_mapping or {}),
        key_column=snapshot.key_column,
        key_type=snapshot.key_type,
        columns=leaving_columns(snapshot.schema),
        rows=row_file(snapshot.schema) is not None,
    )


def usable(destination: Destination) -> bool:
    """Active and enabled. Checked when a delivery is requested, and again at every later step
    that moves data or approves it on its own: an admin's switch stops what is under way."""
    return destination.enabled and destination.state == DestinationState.ACTIVE


def check_compatibility(destination: Destination, snapshot: Snapshot) -> None:
    """Rejected before any approval: an inactive destination, a wrong key type, a mapping that
    names unknown columns, or a recipe that cannot render this snapshot."""
    if destination.state != DestinationState.ACTIVE:
        raise ValidationFailed(
            f"destination is {destination.state}; an admin must activate it first",
            code="destination_not_active",
        )
    if not destination.enabled:
        raise ValidationFailed("destination is disabled", code="destination_disabled")
    if snapshot.key_type not in (destination.accepted_key_types or []):
        raise ValidationFailed(
            f"destination {destination.slug!r} accepts keys of type {destination.accepted_key_types}, snapshot has {snapshot.key_type!r}",
            code="key_type_not_accepted",
        )
    columns = set(leaving_columns(snapshot.schema))  # a file of rows keeps some inside
    missing = [column for column in (destination.attribute_mapping or {}) if column not in columns]
    if missing:
        raise ValidationFailed(
            f"attribute mapping references columns not in the snapshot: {missing}",
            code="mapping_columns_missing",
            details={"missing": missing, "columns": sorted(c for c in columns if c)},
        )
    recipe_for(destination, snapshot)


def public_view(destination: Destination) -> dict[str, Any]:
    """What an agent sees via ``list_destinations``: no credentials, no config internals. For an
    agent-carried destination it also sees the platform, account and recipe it delivers with."""
    config = destination.config or {}
    agent = destination.type == DestinationType.AGENT
    return {
        "id": str(destination.id),
        "slug": destination.slug,
        "name": destination.name,
        "type": destination.type,
        "transport": "agent"
        if agent
        else "feed"
        if destination.type == DestinationType.FEED
        else "padhoc",
        "state": destination.state,
        "accepted_key_types": destination.accepted_key_types,
        "requires_approval": not any(
            rule.get("enabled", True) for rule in destination.auto_approve or []
        ),
        "auto_approve": destination.auto_approve,
        "attribute_mapping": destination.attribute_mapping,
        "enabled": destination.enabled,
        "agent": {
            "platform": config.get("platform"),
            "account": config.get("account"),
            "recipe": config.get("recipe")
            or renditions.PLATFORM_RECIPES.get(str(config.get("platform"))),
        }
        if agent
        else None,
    }


def admin_view(
    destination: Destination, *, base_url: str | None = None, feed_secret: str | None = None
) -> dict[str, Any]:
    """A freshly issued ``feed_secret`` adds the feed's address, which is shown this once."""
    return {
        **public_view(destination),
        "feed_address": feed_address(base_url, feed_secret) if feed_secret and base_url else None,
        "config": destination.config,
        "has_credentials": bool(destination.credentials_enc),
        "proposed_by_token_id": str(destination.proposed_by_token_id)
        if destination.proposed_by_token_id
        else None,
        "proposal_note": destination.proposal_note,
        "activated_at": destination.activated_at.isoformat() if destination.activated_at else None,
        "created_at": destination.created_at.isoformat(),
    }


async def remote_precheck(
    keyring: WorkspaceKeyring, destination: Destination
) -> dict[str, Any] | None:
    """Check the destination account before anyone is asked to approve: Brevo attributes must
    exist (Brevo silently ignores unknown ones), a Resend audience must be reachable."""
    if destination.type not in (DestinationType.BREVO, DestinationType.RESEND):
        return None
    credentials = decrypt_credentials(keyring, destination)
    if destination.type == DestinationType.BREVO:
        from padhoc_core.destinations import brevo

        mapping = dict(destination.attribute_mapping or {})
        if not mapping:
            return {"ok": True, "attributes_checked": []}
        return await asyncio.to_thread(
            brevo.check_mapping,
            str(destination.config.get("api_base", "https://api.brevo.com/v3")),
            str(credentials["api_key"]),
            mapping,
        )
    from padhoc_core.destinations import resend

    return await asyncio.to_thread(
        resend.check_audience,
        str(destination.config.get("api_base", "https://api.resend.com")),
        str(credentials["api_key"]),
        str(destination.config["audience_id"]),
    )
