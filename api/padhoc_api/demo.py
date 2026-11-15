"""Seed the demo workspace used by the compose quickstart and the smoke test. Idempotent."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select

from padhoc_core.adapters.postgres import PostgresConnection
from padhoc_core.audit import Actor
from padhoc_core.config import Settings
from padhoc_core.db import get_database
from padhoc_core.db.models import ApiToken, Destination, Source, SourceTemplate, Workspace
from padhoc_core.enums import Role, TokenKind
from padhoc_core.services import auth as auth_service
from padhoc_core.services import destinations as destinations_service
from padhoc_core.services import sources as sources_service
from padhoc_core.services import workspaces as workspaces_service
from padhoc_core.services.common import get_keyring

DEMO_SLUG = "demo"


async def seed(
    settings: Settings,
    *,
    example_dir: Path,
    source: dict[str, Any],
    demo_bucket_endpoint: str | None,
    admin_email: str,
    admin_password: str,
) -> dict[str, str]:
    database = get_database()
    actor = Actor.system("demo-seed")
    async with database.session() as session:
        user = await auth_service.get_user_by_email(session, admin_email)
        if user is None:
            user = await auth_service.create_user(
                session, email=admin_email, name="Demo admin", password=admin_password, actor=actor
            )

        result = await session.execute(select(Workspace).where(Workspace.slug == DEMO_SLUG))
        workspace = result.scalar_one_or_none()
        if workspace is None:
            workspace = await workspaces_service.create_workspace(
                session, settings, name="Demo club", slug=DEMO_SLUG, owner=user, actor=actor
            )
        elif await workspaces_service.membership_role(session, workspace.id, user.id) is None:
            await workspaces_service.add_member(
                session, workspace, user=user, role=Role.OWNER, actor=actor
            )
        keyring = await get_keyring(session, settings, workspace.id)

        template_row = await session.execute(
            select(SourceTemplate).where(
                SourceTemplate.workspace_id == workspace.id, SourceTemplate.slug == "fanalists"
            )
        )
        template = template_row.scalar_one_or_none()
        if template is None:
            views_sql = (
                (example_dir / "sql" / "01_demo_schema.sql").read_text("utf-8")
                if (example_dir / "sql" / "01_demo_schema.sql").is_file()
                else None
            )
            template = await sources_service.create_template(
                session,
                workspace,
                name="Fanalists customer database",
                slug="fanalists",
                description="One catalog for every Fanalists customer database (same table structure)",
                views_schema="padhoc",
                views_sql=views_sql,
                actor=actor,
            )
        if await sources_service.published_catalog(session, template.id) is None:
            catalog = sources_service.parse_catalog(
                (example_dir / "catalog.yaml").read_text("utf-8")
            )
            version = await sources_service.create_catalog_draft(
                session,
                template,
                catalog=catalog,
                notes="demo catalog",
                created_by=user,
                actor=actor,
            )
            await sources_service.publish_catalog(session, version, actor=actor)

        source_row = await session.execute(
            select(Source).where(Source.workspace_id == workspace.id, Source.slug == "demo-club")
        )
        src = source_row.scalar_one_or_none()
        if src is None:
            src = await sources_service.create_source(
                session,
                workspace,
                keyring,
                template=template,
                name="Demo club (Postgres)",
                slug="demo-club",
                connection=PostgresConnection.model_validate(source),
                key_column="email",
                key_type="email",
                default_country="NL",
                max_rows=settings.default_max_rows,
                statement_timeout_ms=settings.default_statement_timeout_ms,
                default_ttl_days=settings.default_ttl_days,
                actor=actor,
            )

        destination_rows = await session.execute(
            select(Destination).where(Destination.workspace_id == workspace.id)
        )
        existing: dict[str, Destination] = {d.slug: d for d in destination_rows.scalars()}
        # The demo S3 destination drops files in Padhoc's own bucket, so it needs one.
        if (
            "analytics-bucket" not in existing
            and settings.storage == "s3"
            and demo_bucket_endpoint
            and settings.s3_secret_key is not None
        ):
            existing["analytics-bucket"] = await destinations_service.create_destination(
                session,
                workspace,
                keyring,
                name="Analytics bucket (demo S3)",
                slug="analytics-bucket",
                dest_type="s3",
                config={
                    "bucket": settings.s3_bucket,
                    "endpoint": demo_bucket_endpoint,
                    "region": settings.s3_region,
                    "prefix": "demo-exports/",
                    "path_style": settings.s3_path_style,
                    "format": "parquet",
                },
                credentials={
                    "access_key": settings.s3_access_key,
                    "secret_key": settings.s3_secret_key.get_secret_value(),
                },
                accepted_key_types=None,
                attribute_mapping=None,
                auto_approve=[{"purpose": "analysis", "max_rows": 10_000}],
                actor=actor,
            )
        if "rondo" not in existing:
            existing["rondo"] = await destinations_service.create_destination(
                session,
                workspace,
                keyring,
                name="Rondo (pull via grant)",
                slug="rondo",
                dest_type="pull",
                config={
                    "description": "An agent-first sender fetches approved snapshots with its service token"
                },
                credentials=None,
                accepted_key_types=None,
                attribute_mapping=None,
                auto_approve=None,
                actor=actor,
            )
        if "brevo" not in existing:
            existing["brevo"] = await destinations_service.create_destination(
                session,
                workspace,
                keyring,
                name="Brevo (placeholder key)",
                slug="brevo",
                dest_type="brevo",
                config={"folder_id": None, "update_existing_contacts": True},
                credentials={"api_key": "xkeysib-REPLACE-ME"},
                accepted_key_types=None,
                attribute_mapping={"first_name": "FIRSTNAME", "last_name": "LASTNAME"},
                auto_approve=None,
                actor=actor,
            )

        tokens = {
            t.name: t
            for t in (
                await session.execute(
                    select(ApiToken).where(
                        ApiToken.workspace_id == workspace.id, ApiToken.revoked_at.is_(None)
                    )
                )
            ).scalars()
        }
        agent_secret = "(already created; revoke and re-run demo-seed to get a new one)"  # noqa: S105
        service_secret = agent_secret
        if "demo-agent" not in tokens:
            _, agent_secret = await auth_service.create_api_token(
                session,
                workspace_id=workspace.id,
                kind=TokenKind.AGENT,
                name="demo-agent",
                source_ids=None,
                purposes=None,
                destination_id=None,
                expires_at=None,
                created_by=user,
                actor=actor,
            )
        if "demo-rondo-service" not in tokens:
            _, service_secret = await auth_service.create_api_token(
                session,
                workspace_id=workspace.id,
                kind=TokenKind.SERVICE,
                name="demo-rondo-service",
                source_ids=None,
                purposes=None,
                destination_id=existing["rondo"].id,
                expires_at=None,
                created_by=user,
                actor=actor,
            )
        await session.commit()
        return {
            "workspace_id": str(workspace.id),
            "source_slug": src.slug,
            "agent_token": agent_secret,
            "service_token": service_secret,
            "pull_destination": "rondo",
        }
