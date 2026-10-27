"""Templates, catalogs and sources. ``describe`` and ``datasets`` are the agent-facing views."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter

from sealpod_api.deps import SessionDep, WorkspaceDep
from sealpod_api.schemas import (
    CatalogDraftCreate,
    CatalogDraftUpdate,
    ConnectionTest,
    SourceCreate,
    SourceUpdate,
    TemplateCreate,
    TemplateUpdate,
)
from sealpod_core.adapters.postgres import PostgresConnection
from sealpod_core.catalog.schema import Catalog, catalog_to_yaml
from sealpod_core.errors import NotFound, ValidationFailed
from sealpod_core.services import sources as sources_service
from sealpod_core.services.common import parse_uuid

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["sources"])


def _template_view(template: Any, published_version: int | None = None) -> dict[str, Any]:
    return {
        "id": str(template.id),
        "slug": template.slug,
        "name": template.name,
        "description": template.description,
        "views_schema": template.views_schema,
        "views_sql": template.views_sql,
        "published_version": published_version,
        "created_at": template.created_at.isoformat(),
    }


def _version_view(version: Any, *, include_catalog: bool = False) -> dict[str, Any]:
    data = {
        "id": str(version.id),
        "template_id": str(version.template_id),
        "version": version.version,
        "status": version.status,
        "notes": version.notes,
        "created_at": version.created_at.isoformat(),
        "published_at": version.published_at.isoformat() if version.published_at else None,
        "datasets": [d.get("name") for d in version.catalog.get("datasets", [])],
    }
    if include_catalog:
        data["catalog"] = version.catalog
        data["yaml"] = catalog_to_yaml(Catalog.model_validate(version.catalog))
    return data


def _source_view(source: Any, *, template: Any = None) -> dict[str, Any]:
    return {
        "id": str(source.id),
        "slug": source.slug,
        "name": source.name,
        "type": source.type,
        "template_id": str(source.template_id),
        "template_slug": template.slug if template else None,
        "connection": source.connection_meta,
        "key_column": source.key_column,
        "key_type": source.key_type,
        "default_country": source.default_country,
        "max_rows": source.max_rows,
        "statement_timeout_ms": source.statement_timeout_ms,
        "default_ttl_days": source.default_ttl_days,
        "enabled": source.enabled,
        "created_at": source.created_at.isoformat(),
    }


# --- templates ----------------------------------------------------------------------------------


@router.get("/templates")
async def list_templates(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    items = []
    for template in await sources_service.list_templates(session, ctx.workspace.id):
        published = await sources_service.published_catalog(session, template.id)
        items.append(_template_view(template, published.version if published else None))
    return {"items": items}


@router.post("/templates")
async def create_template(
    body: TemplateCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    template = await sources_service.create_template(
        session,
        ctx.workspace,
        name=body.name,
        slug=body.slug,
        description=body.description,
        views_schema=body.views_schema,
        views_sql=body.views_sql,
        actor=ctx.principal.actor(),
    )
    return _template_view(template)


@router.get("/templates/{template_id}")
async def get_template(
    template_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_member()
    template = await sources_service.get_template(session, ctx.workspace.id, template_id)
    published = await sources_service.published_catalog(session, template.id)
    versions = await sources_service.list_catalog_versions(session, template.id)
    return {
        **_template_view(template, published.version if published else None),
        "versions": [_version_view(v) for v in versions],
    }


@router.patch("/templates/{template_id}")
async def update_template(
    template_id: uuid.UUID, body: TemplateUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    template = await sources_service.get_template(session, ctx.workspace.id, template_id)
    await sources_service.update_template(
        session,
        template,
        name=body.name,
        description=body.description,
        views_sql=body.views_sql,
        actor=ctx.principal.actor(),
    )
    return _template_view(template)


# --- catalog versions ---------------------------------------------------------------------------


@router.post("/templates/{template_id}/catalogs")
async def create_catalog_draft(
    template_id: uuid.UUID, body: CatalogDraftCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    template = await sources_service.get_template(session, ctx.workspace.id, template_id)
    if body.from_source_id:
        source = await sources_service.get_source(session, ctx.workspace.id, body.from_source_id)
        catalog = await sources_service.introspect_source(
            await ctx.keyring(), source, template.views_schema
        )
        catalog.name = catalog.name or template.name
    elif body.yaml is not None:
        catalog = sources_service.parse_catalog(body.yaml)
    elif body.catalog is not None:
        catalog = sources_service.parse_catalog(body.catalog)
    else:
        raise ValidationFailed("provide catalog, yaml or from_source_id")
    version = await sources_service.create_catalog_draft(
        session,
        template,
        catalog=catalog,
        notes=body.notes,
        created_by=ctx.principal.user,
        actor=ctx.principal.actor(),
    )
    return _version_view(version, include_catalog=True)


@router.get("/catalogs/{version_id}")
async def get_catalog_version(
    version_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_member()
    version = await sources_service.get_catalog_version(session, ctx.workspace.id, version_id)
    return _version_view(version, include_catalog=True)


@router.put("/catalogs/{version_id}")
async def update_catalog_draft(
    version_id: uuid.UUID, body: CatalogDraftUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    version = await sources_service.get_catalog_version(session, ctx.workspace.id, version_id)
    if body.yaml is not None:
        catalog = sources_service.parse_catalog(body.yaml)
    elif body.catalog is not None:
        catalog = sources_service.parse_catalog(body.catalog)
    else:
        raise ValidationFailed("provide catalog or yaml")
    await sources_service.update_catalog_draft(
        session, version, catalog=catalog, notes=body.notes, actor=ctx.principal.actor()
    )
    return _version_view(version, include_catalog=True)


@router.post("/catalogs/{version_id}/publish")
async def publish_catalog(
    version_id: uuid.UUID, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    version = await sources_service.get_catalog_version(session, ctx.workspace.id, version_id)
    await sources_service.publish_catalog(session, version, actor=ctx.principal.actor())
    return _version_view(version)


# --- sources ------------------------------------------------------------------------------------


@router.get("/sources")
async def list_sources(ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    """Agents see only the sources their token is scoped to."""
    ctx.principal.require_member()
    templates = {t.id: t for t in await sources_service.list_templates(session, ctx.workspace.id)}
    items = []
    for source in await sources_service.list_sources(session, ctx.workspace.id):
        if not ctx.principal.allowed_source(source.id):
            continue
        if ctx.principal.is_token and not source.enabled:
            continue
        view = _source_view(source, template=templates.get(source.template_id))
        if ctx.principal.is_token:
            view = {
                k: v for k, v in view.items() if k not in ("connection", "statement_timeout_ms")
            }
        items.append(view)
    return {"items": items}


@router.post("/sources")
async def create_source(
    body: SourceCreate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    template = await sources_service.get_template(
        session, ctx.workspace.id, parse_uuid(body.template_id, "template")
    )
    source = await sources_service.create_source(
        session,
        ctx.workspace,
        await ctx.keyring(),
        template=template,
        name=body.name,
        slug=body.slug,
        connection=PostgresConnection.model_validate(body.connection.model_dump()),
        key_column=body.key_column,
        key_type=body.key_type,
        default_country=body.default_country,
        max_rows=body.max_rows or ctx.policy.default_max_rows,
        statement_timeout_ms=body.statement_timeout_ms or ctx.settings.default_statement_timeout_ms,
        default_ttl_days=min(
            body.default_ttl_days or ctx.policy.default_ttl_days, ctx.policy.max_ttl_days
        ),
        actor=ctx.principal.actor(),
    )
    return _source_view(source, template=template)


@router.post("/sources/test-connection")
async def test_connection(body: ConnectionTest, ctx: WorkspaceDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    return await sources_service.test_connection(
        PostgresConnection.model_validate(body.connection.model_dump()), body.statement_timeout_ms
    )


@router.get("/sources/{source_ref}")
async def get_source(source_ref: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_member()
    source = await sources_service.get_source(session, ctx.workspace.id, source_ref)
    if not ctx.principal.allowed_source(source.id):
        raise NotFound("source not found", code="unknown_source")
    template = await sources_service.get_template(session, ctx.workspace.id, source.template_id)
    view = _source_view(source, template=template)
    if ctx.principal.is_token:
        view = {k: v for k, v in view.items() if k not in ("connection", "statement_timeout_ms")}
    return view


@router.patch("/sources/{source_ref}")
async def update_source(
    source_ref: str, body: SourceUpdate, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_manage()
    source = await sources_service.get_source(session, ctx.workspace.id, source_ref)
    await sources_service.update_source(
        session,
        source,
        await ctx.keyring(),
        name=body.name,
        connection=PostgresConnection.model_validate(body.connection.model_dump())
        if body.connection
        else None,
        key_column=body.key_column,
        key_type=body.key_type,
        default_country=body.default_country,
        max_rows=body.max_rows,
        statement_timeout_ms=body.statement_timeout_ms,
        default_ttl_days=min(body.default_ttl_days, ctx.policy.max_ttl_days)
        if body.default_ttl_days
        else None,
        enabled=body.enabled,
        actor=ctx.principal.actor(),
    )
    return _source_view(source)


@router.post("/sources/{source_ref}/test")
async def test_source(source_ref: str, ctx: WorkspaceDep, session: SessionDep) -> dict[str, Any]:
    ctx.principal.require_manage()
    source = await sources_service.get_source(session, ctx.workspace.id, source_ref)
    return await sources_service.test_source(await ctx.keyring(), source)


@router.get("/sources/{source_ref}/describe")
async def describe_source(
    source_ref: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    """What the agent learns about a source: datasets, columns, segments, examples. Never rows."""
    ctx.principal.require_member()
    source = await sources_service.get_source(session, ctx.workspace.id, source_ref)
    if not ctx.principal.allowed_source(source.id):
        raise NotFound("source not found", code="unknown_source")
    template = await sources_service.get_template(session, ctx.workspace.id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    purposes = ctx.principal.token.scopes.get("purposes") if ctx.principal.token else None
    catalog = (
        Catalog.model_validate(version.catalog).describe(purposes=purposes or None)
        if version
        else None
    )
    return {
        "source": {
            "id": str(source.id),
            "slug": source.slug,
            "name": source.name,
            "type": source.type,
            "query_language": "sql",
        },
        "key": {
            "column": source.key_column,
            "type": source.key_type,
            "default_country": source.default_country,
        },
        "limits": {"max_rows": source.max_rows, "default_ttl_days": source.default_ttl_days},
        "catalog_version": version.version if version else None,
        "catalog": catalog,
        "how_to_query": (
            "Write one SELECT over the datasets below (no schema prefix needed). Include the key column in the output; "
            "only exportable columns may be selected. Use {{segment:slug}} for named segments and :asof for the current "
            "time. Call preview_query before create_snapshot."
        ),
    }


@router.get("/sources/{source_ref}/datasets/{dataset}")
async def get_dataset(
    source_ref: str, dataset: str, ctx: WorkspaceDep, session: SessionDep
) -> dict[str, Any]:
    ctx.principal.require_member()
    source = await sources_service.get_source(session, ctx.workspace.id, source_ref)
    if not ctx.principal.allowed_source(source.id):
        raise NotFound("source not found", code="unknown_source")
    template = await sources_service.get_template(session, ctx.workspace.id, source.template_id)
    version = await sources_service.published_catalog(session, template.id)
    if version is None:
        raise NotFound("the source has no published catalog", code="no_catalog")
    described = Catalog.model_validate(version.catalog).describe_dataset(dataset)
    if described is None:
        raise NotFound(f"dataset {dataset!r} is not in the catalog", code="unknown_dataset")
    return {"source_id": str(source.id), "catalog_version": version.version, **described}
