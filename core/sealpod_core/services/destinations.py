"""Destinations: where snapshots may go. Only an admin configures them; an agent can only
pick one by name. This is the main protection against exfiltration through prompt injection."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sealpod_core import audit
from sealpod_core.audit import Actor
from sealpod_core.crypto import WorkspaceKeyring
from sealpod_core.db.models import Destination, Snapshot, Workspace
from sealpod_core.enums import DestinationType
from sealpod_core.errors import Conflict, NotFound, ValidationFailed
from sealpod_core.services.common import slugify, validate_slug

DEFAULT_ACCEPTED: dict[str, list[str]] = {
    DestinationType.BREVO: ["email"],
    DestinationType.RESEND: ["email"],
    DestinationType.S3: ["email", "phone", "id"],
    DestinationType.PULL: ["email", "phone", "id"],
}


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
    prefix: str = "sealpod/"
    path_style: bool = False
    format: Literal["parquet", "csv"] = "parquet"


class S3Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_key: str
    secret_key: str


class PullConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = ""


class AutoApproveRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: str
    max_rows: int = Field(ge=1)


CONFIG_MODELS: dict[str, type[BaseModel]] = {
    DestinationType.BREVO: BrevoConfig,
    DestinationType.RESEND: ResendConfig,
    DestinationType.S3: S3Config,
    DestinationType.PULL: PullConfig,
}
CREDENTIAL_MODELS: dict[str, type[BaseModel] | None] = {
    DestinationType.BREVO: BrevoCredentials,
    DestinationType.RESEND: ResendCredentials,
    DestinationType.S3: S3Credentials,
    DestinationType.PULL: None,
}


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


def validate_rules(rules: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    try:
        return [AutoApproveRule.model_validate(rule).model_dump() for rule in rules or []]
    except ValidationError as exc:
        raise ValidationFailed(f"invalid auto_approve rule: {exc.errors()[0]['msg']}") from exc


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
    accepted = accepted_key_types or DEFAULT_ACCEPTED[DestinationType(dest_type)]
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
        destination.config = validate_config(destination.type, config)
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
        destination.auto_approve = validate_rules(auto_approve)
        changes["auto_approve"] = destination.auto_approve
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


def auto_approve_rule(
    destination: Destination, purpose: str, row_count: int
) -> dict[str, Any] | None:
    for rule in destination.auto_approve or []:
        if rule.get("purpose") == purpose and row_count <= int(rule.get("max_rows", 0)):
            return dict(rule)
    return None


def check_compatibility(destination: Destination, snapshot: Snapshot) -> None:
    """Rejected before any approval: wrong key type or a mapping that names unknown columns."""
    if not destination.enabled:
        raise ValidationFailed("destination is disabled", code="destination_disabled")
    if snapshot.key_type not in (destination.accepted_key_types or []):
        raise ValidationFailed(
            f"destination {destination.slug!r} accepts keys of type {destination.accepted_key_types}, snapshot has {snapshot.key_type!r}",
            code="key_type_not_accepted",
        )
    columns = {c.get("name") for c in (snapshot.schema or {}).get("columns", [])}
    missing = [column for column in (destination.attribute_mapping or {}) if column not in columns]
    if missing:
        raise ValidationFailed(
            f"attribute mapping references columns not in the snapshot: {missing}",
            code="mapping_columns_missing",
            details={"missing": missing, "columns": sorted(c for c in columns if c)},
        )


def public_view(destination: Destination) -> dict[str, Any]:
    """What an agent sees via ``list_destinations``: no credentials, no config internals."""
    return {
        "id": str(destination.id),
        "slug": destination.slug,
        "name": destination.name,
        "type": destination.type,
        "accepted_key_types": destination.accepted_key_types,
        "requires_approval": not destination.auto_approve,
        "auto_approve": destination.auto_approve,
        "attribute_mapping": destination.attribute_mapping,
        "enabled": destination.enabled,
    }


def admin_view(destination: Destination) -> dict[str, Any]:
    return {
        **public_view(destination),
        "config": destination.config,
        "has_credentials": bool(destination.credentials_enc),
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
        from sealpod_core.destinations import brevo

        mapping = dict(destination.attribute_mapping or {})
        if not mapping:
            return {"ok": True, "attributes_checked": []}
        return await asyncio.to_thread(
            brevo.check_mapping,
            str(destination.config.get("api_base", "https://api.brevo.com/v3")),
            str(credentials["api_key"]),
            mapping,
        )
    from sealpod_core.destinations import resend

    return await asyncio.to_thread(
        resend.check_audience,
        str(destination.config.get("api_base", "https://api.resend.com")),
        str(credentials["api_key"]),
        str(destination.config["audience_id"]),
    )
