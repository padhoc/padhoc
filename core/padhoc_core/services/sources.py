"""Source templates, catalog versions and sources (connections)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from padhoc_core import audit
from padhoc_core.adapters import targets
from padhoc_core.adapters.base import SourceAdapter
from padhoc_core.adapters.postgres import PostgresAdapter, PostgresConnection
from padhoc_core.adapters.trino import TrinoAdapter, TrinoConnection
from padhoc_core.audit import Actor
from padhoc_core.catalog.schema import Catalog, catalog_from_yaml
from padhoc_core.crypto import WorkspaceKeyring
from padhoc_core.db.models import CatalogVersion, Source, SourceTemplate, User, Workspace
from padhoc_core.errors import Conflict, InvalidState, NotFound, ValidationFailed
from padhoc_core.services.common import slugify, validate_slug

KEY_TYPES = ("email", "phone", "id")


def _now() -> datetime:
    return datetime.now(UTC)


# --- templates --------------------------------------------------------------------------------


async def list_templates(session: AsyncSession, workspace_id: uuid.UUID) -> list[SourceTemplate]:
    result = await session.execute(
        select(SourceTemplate)
        .where(SourceTemplate.workspace_id == workspace_id)
        .order_by(SourceTemplate.name)
    )
    return list(result.scalars())


async def get_template(
    session: AsyncSession, workspace_id: uuid.UUID, template_id: uuid.UUID
) -> SourceTemplate:
    template = await session.get(SourceTemplate, template_id)
    if template is None or template.workspace_id != workspace_id:
        raise NotFound("template not found")
    return template


async def create_template(
    session: AsyncSession,
    workspace: Workspace,
    *,
    name: str,
    slug: str | None,
    description: str | None,
    views_schema: str,
    views_sql: str | None,
    actor: Actor,
) -> SourceTemplate:
    slug = validate_slug(slug) if slug else slugify(name)
    existing = await session.execute(
        select(SourceTemplate).where(
            SourceTemplate.workspace_id == workspace.id, SourceTemplate.slug == slug
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise Conflict(f"template {slug!r} exists")
    validate_slug(views_schema.replace("_", "-"), "views schema")
    template = SourceTemplate(
        workspace_id=workspace.id,
        name=name.strip(),
        slug=slug,
        description=description,
        views_schema=views_schema,
        views_sql=views_sql,
    )
    session.add(template)
    await session.flush()
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="template.created",
        object_type="template",
        object_id=template.id,
        details={"slug": slug},
    )
    return template


async def update_template(
    session: AsyncSession,
    template: SourceTemplate,
    *,
    name: str | None,
    description: str | None,
    views_sql: str | None,
    actor: Actor,
) -> SourceTemplate:
    if name is not None:
        template.name = name.strip()
    if description is not None:
        template.description = description
    if views_sql is not None:
        template.views_sql = views_sql
    audit.record(
        session,
        workspace_id=template.workspace_id,
        actor=actor,
        action="template.updated",
        object_type="template",
        object_id=template.id,
    )
    return template


# --- catalog versions -------------------------------------------------------------------------


def parse_catalog(payload: dict[str, Any] | str) -> Catalog:
    try:
        if isinstance(payload, str):
            return catalog_from_yaml(payload)
        return Catalog.model_validate(payload)
    except (ValidationError, ValueError) as exc:
        raise ValidationFailed(f"invalid catalog: {exc}", code="invalid_catalog") from exc


async def list_catalog_versions(
    session: AsyncSession, template_id: uuid.UUID
) -> list[CatalogVersion]:
    result = await session.execute(
        select(CatalogVersion)
        .where(CatalogVersion.template_id == template_id)
        .order_by(CatalogVersion.version.desc())
    )
    return list(result.scalars())


async def get_catalog_version(
    session: AsyncSession, workspace_id: uuid.UUID, version_id: uuid.UUID
) -> CatalogVersion:
    version = await session.get(CatalogVersion, version_id)
    if version is None or version.workspace_id != workspace_id:
        raise NotFound("catalog version not found")
    return version


async def published_catalog(session: AsyncSession, template_id: uuid.UUID) -> CatalogVersion | None:
    result = await session.execute(
        select(CatalogVersion)
        .where(CatalogVersion.template_id == template_id, CatalogVersion.status == "published")
        .order_by(CatalogVersion.version.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_catalog_draft(
    session: AsyncSession,
    template: SourceTemplate,
    *,
    catalog: Catalog,
    notes: str | None,
    created_by: User | None,
    actor: Actor,
) -> CatalogVersion:
    result = await session.execute(
        select(func.coalesce(func.max(CatalogVersion.version), 0)).where(
            CatalogVersion.template_id == template.id
        )
    )
    next_version = int(result.scalar_one()) + 1
    version = CatalogVersion(
        workspace_id=template.workspace_id,
        template_id=template.id,
        version=next_version,
        status="draft",
        catalog=json.loads(catalog.model_dump_json(exclude_none=True)),
        notes=notes,
        created_by_user_id=created_by.id if created_by else None,
    )
    session.add(version)
    await session.flush()
    audit.record(
        session,
        workspace_id=template.workspace_id,
        actor=actor,
        action="catalog.draft_created",
        object_type="catalog_version",
        object_id=version.id,
        details={"template": template.slug, "version": next_version},
    )
    return version


async def update_catalog_draft(
    session: AsyncSession,
    version: CatalogVersion,
    *,
    catalog: Catalog,
    notes: str | None,
    actor: Actor,
) -> CatalogVersion:
    if version.status != "draft":
        raise InvalidState("only drafts can be edited; create a new draft instead")
    version.catalog = json.loads(catalog.model_dump_json(exclude_none=True))
    if notes is not None:
        version.notes = notes
    audit.record(
        session,
        workspace_id=version.workspace_id,
        actor=actor,
        action="catalog.draft_updated",
        object_type="catalog_version",
        object_id=version.id,
    )
    return version


async def publish_catalog(
    session: AsyncSession, version: CatalogVersion, *, actor: Actor
) -> CatalogVersion:
    if version.status != "draft":
        raise InvalidState("only drafts can be published")
    catalog = Catalog.model_validate(version.catalog)
    if not catalog.datasets:
        raise ValidationFailed("a catalog needs at least one dataset before publishing")
    for dataset in catalog.datasets:
        if not dataset.purposes:
            raise ValidationFailed(
                f"dataset {dataset.name!r} has no purposes; nothing could ever use it"
            )
    version.status = "published"
    version.published_at = _now()
    audit.record(
        session,
        workspace_id=version.workspace_id,
        actor=actor,
        action="catalog.published",
        object_type="catalog_version",
        object_id=version.id,
        details={"version": version.version},
    )
    return version


# --- sources ----------------------------------------------------------------------------------


async def list_sources(session: AsyncSession, workspace_id: uuid.UUID) -> list[Source]:
    result = await session.execute(
        select(Source).where(Source.workspace_id == workspace_id).order_by(Source.name)
    )
    return list(result.scalars())


async def get_source(
    session: AsyncSession, workspace_id: uuid.UUID, source_ref: str | uuid.UUID
) -> Source:
    """Look a source up by id or slug."""
    source: Source | None = None
    try:
        source_id = uuid.UUID(str(source_ref))
    except ValueError:
        source_id = None
    if source_id is not None:
        source = await session.get(Source, source_id)
    if source is None:
        result = await session.execute(
            select(Source).where(
                Source.workspace_id == workspace_id, Source.slug == str(source_ref)
            )
        )
        source = result.scalar_one_or_none()
    if source is None or source.workspace_id != workspace_id:
        raise NotFound(f"source {source_ref!r} not found", code="unknown_source")
    return source


Connection = PostgresConnection | TrinoConnection


def parse_connection(data: dict[str, Any]) -> Connection:
    """Connection settings from the API: ``type`` picks PostgreSQL (default) or Trino."""
    fields = {key: value for key, value in data.items() if value is not None}
    kind = fields.pop("type", "postgres")
    try:
        if kind == "trino":
            for unused in ("dbname", "sslmode", "options"):
                fields.pop(unused, None)
            return TrinoConnection.model_validate(fields)
        if kind != "postgres":
            raise ValidationFailed(f"unsupported source type {kind!r}; supported: postgres, trino")
        for unused in ("catalog", "http_scheme", "verify_tls"):
            fields.pop(unused, None)
        if not fields.get("dbname"):
            raise ValidationFailed("a PostgreSQL connection needs dbname")
        connection = PostgresConnection.model_validate(fields)
        targets.check_options(connection.options)
        return connection
    except ValidationError as exc:
        raise ValidationFailed(f"invalid connection: {exc.errors()[0]['msg']}") from exc


# Connection settings that say where a source's password is sent, and how it is protected on the
# way: changing one needs the password in the same request.
_PASSWORD_TARGET: dict[str, tuple[str, ...]] = {
    "postgres": ("host", "port", "sslmode", "options"),
    "trino": ("host", "port", "http_scheme", "verify_tls"),
}


def source_type(connection: Connection) -> str:
    return "trino" if isinstance(connection, TrinoConnection) else "postgres"


def encrypt_connection(
    keyring: WorkspaceKeyring, source_id: uuid.UUID, connection: Connection
) -> str:
    return keyring.encrypt_secret(connection.model_dump_json(), f"source:{source_id}")


def decrypt_connection(keyring: WorkspaceKeyring, source: Source) -> Connection:
    raw = keyring.decrypt_secret(source.connection_enc, f"source:{source.id}")
    if source.type == "trino":
        return TrinoConnection.model_validate_json(raw)
    return PostgresConnection.model_validate_json(raw)


async def create_source(
    session: AsyncSession,
    workspace: Workspace,
    keyring: WorkspaceKeyring,
    *,
    template: SourceTemplate,
    name: str,
    slug: str | None,
    connection: Connection,
    key_column: str,
    key_type: str,
    default_country: str | None,
    max_rows: int,
    statement_timeout_ms: int,
    default_ttl_days: int,
    actor: Actor,
    agent_sql: bool = False,
) -> Source:
    slug = validate_slug(slug) if slug else slugify(name)
    if key_type not in KEY_TYPES:
        raise ValidationFailed(f"key_type must be one of {KEY_TYPES}")
    if key_type == "phone" and not default_country:
        raise ValidationFailed("phone keys need a default_country (ISO 3166-1 alpha-2)")
    existing = await session.execute(
        select(Source).where(Source.workspace_id == workspace.id, Source.slug == slug)
    )
    if existing.scalar_one_or_none() is not None:
        raise Conflict(f"source {slug!r} exists")
    source = Source(
        workspace_id=workspace.id,
        template_id=template.id,
        slug=slug,
        name=name.strip(),
        type=source_type(connection),
        connection_enc="",
        connection_meta=connection.public_meta(),
        key_column=key_column,
        key_type=key_type,
        default_country=default_country.upper() if default_country else None,
        max_rows=max_rows,
        statement_timeout_ms=statement_timeout_ms,
        default_ttl_days=default_ttl_days,
        agent_sql=agent_sql,
    )
    session.add(source)
    await session.flush()
    source.connection_enc = encrypt_connection(keyring, source.id, connection)
    audit.record(
        session,
        workspace_id=workspace.id,
        actor=actor,
        action="source.created",
        object_type="source",
        object_id=source.id,
        details={
            "slug": slug,
            "template": template.slug,
            "key_type": key_type,
            "type": source.type,
            "host": connection.host,
            "agent_sql": agent_sql,
        },
    )
    return source


async def update_source(
    session: AsyncSession,
    source: Source,
    keyring: WorkspaceKeyring,
    *,
    name: str | None,
    connection: Connection | None,
    key_column: str | None,
    key_type: str | None,
    default_country: str | None,
    max_rows: int | None,
    statement_timeout_ms: int | None,
    default_ttl_days: int | None,
    enabled: bool | None,
    actor: Actor,
    agent_sql: bool | None = None,
) -> Source:
    changes: dict[str, Any] = {}
    if name is not None:
        source.name = name.strip()
        changes["name"] = source.name
    if connection is not None:
        if source_type(connection) != source.type:
            raise ValidationFailed("a source keeps its type; add a new source instead")
        if not connection.password:
            # An empty password on update means "keep the stored one": the console never has it.
            # Not for a new address, though: the stored password may not follow the source to a
            # server of the caller's choosing (secrets are write-only through the API).
            stored = decrypt_connection(keyring, source)
            moved = [
                name
                for name in _PASSWORD_TARGET[source_type(connection)]
                if getattr(connection, name) != getattr(stored, name)
            ]
            if moved and stored.password:
                raise ValidationFailed(
                    f"changing {', '.join(moved)} needs the password again: it is sent there",
                    details={"fields": moved},
                )
            connection = connection.model_copy(update={"password": stored.password})
        source.connection_enc = encrypt_connection(keyring, source.id, connection)
        source.connection_meta = connection.public_meta()
        changes["connection"] = connection.public_meta()
    if key_column is not None:
        source.key_column = key_column
        changes["key_column"] = key_column
    if key_type is not None:
        if key_type not in KEY_TYPES:
            raise ValidationFailed(f"key_type must be one of {KEY_TYPES}")
        source.key_type = key_type
        changes["key_type"] = key_type
    if default_country is not None:
        source.default_country = default_country.upper()
        changes["default_country"] = source.default_country
    if max_rows is not None:
        source.max_rows = max_rows
        changes["max_rows"] = max_rows
    if statement_timeout_ms is not None:
        source.statement_timeout_ms = statement_timeout_ms
        changes["statement_timeout_ms"] = statement_timeout_ms
    if default_ttl_days is not None:
        source.default_ttl_days = default_ttl_days
        changes["default_ttl_days"] = default_ttl_days
    if enabled is not None:
        source.enabled = enabled
        changes["enabled"] = enabled
    if agent_sql is not None:
        source.agent_sql = agent_sql
        changes["agent_sql"] = agent_sql
    audit.record(
        session,
        workspace_id=source.workspace_id,
        actor=actor,
        action="source.updated",
        object_type="source",
        object_id=source.id,
        details=changes,
    )
    return source


def adapter_for(keyring: WorkspaceKeyring, source: Source) -> SourceAdapter:
    if source.type not in ("postgres", "trino"):
        raise ValidationFailed(f"unsupported source type {source.type!r}")
    return _adapter(decrypt_connection(keyring, source), source.statement_timeout_ms)


def _adapter(connection: Connection, statement_timeout_ms: int) -> SourceAdapter:
    if isinstance(connection, TrinoConnection):
        return TrinoAdapter(connection=connection, statement_timeout_ms=statement_timeout_ms)
    return PostgresAdapter(connection=connection, statement_timeout_ms=statement_timeout_ms)


async def test_source(keyring: WorkspaceKeyring, source: Source) -> dict[str, Any]:
    adapter = adapter_for(keyring, source)
    return await asyncio.to_thread(adapter.test)


async def test_connection(connection: Connection, statement_timeout_ms: int) -> dict[str, Any]:
    return await asyncio.to_thread(_adapter(connection, statement_timeout_ms).test)


async def introspect_source(
    keyring: WorkspaceKeyring, source: Source, views_schema: str
) -> Catalog:
    adapter = adapter_for(keyring, source)
    return await asyncio.to_thread(adapter.introspect, views_schema)
