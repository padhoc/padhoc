"""``padhoc-server``: serve, migrate, keygen, admin, demo-seed, setup-link."""

from __future__ import annotations

import asyncio
import getpass
import logging
import os
from pathlib import Path

import click

from padhoc_core.config import get_settings, reset_settings_cache
from padhoc_core.logging import configure_logging


@click.group()
def main() -> None:
    """Padhoc server commands."""


@main.command()
@click.option("--host", default="0.0.0.0", show_default=True)  # noqa: S104 - container default
@click.option("--port", default=8000, show_default=True, type=int, envvar="PORT")
@click.option("--reload", is_flag=True, help="auto-reload (development)")
@click.option("--migrate/--no-migrate", default=True, help="run migrations before serving")
@click.option(
    "--with-worker",
    is_flag=True,
    help="also run the job worker in this process (same as PADHOC_RUN_WORKER=true)",
)
def serve(host: str, port: int, reload: bool, migrate: bool, with_worker: bool) -> None:
    """Run the API, MCP server and console."""
    import uvicorn

    if with_worker:
        # Through the environment, so the app factory (and a reloaded child) sees it too.
        os.environ["PADHOC_RUN_WORKER"] = "true"
        reset_settings_cache()
    settings = get_settings()
    configure_logging(settings.log_level)
    if migrate:
        from padhoc_core.db.migrate import migrate_all

        migrate_all(settings.sqlalchemy_url, settings.psycopg_url)
    uvicorn.run(
        "padhoc_api.app:get_asgi_app",
        factory=True,
        host=host,
        port=port,
        reload=reload,
        log_level=settings.log_level.lower(),
        # X-Forwarded-For only from FORWARDED_ALLOW_IPS (default loopback): from any peer it
        # let a client choose the address its actions are recorded under. The scheme comes from
        # ForwardedProto, the client's address behind an edge from PADHOC_CLIENT_IP_HEADER.
        proxy_headers=True,
    )


@main.command()
def migrate() -> None:
    """Apply database migrations (Alembic) and the job queue schema."""
    from padhoc_core.db.migrate import migrate_all

    settings = get_settings()
    configure_logging(settings.log_level)
    migrate_all(settings.sqlalchemy_url, settings.psycopg_url)
    click.echo("database is up to date")


@main.command()
def keygen() -> None:
    """Print a new master key for PADHOC_MASTER_KEY."""
    from padhoc_core.crypto import generate_master_key

    click.echo(generate_master_key())


@main.command("copy-files")
@click.option("--from", "source", type=click.Choice(["postgres", "s3"]), required=True)
@click.option("--to", "target", type=click.Choice(["postgres", "s3"]), required=True)
def copy_files(source: str, target: str) -> None:
    """Copy every file between the database and a bucket, e.g. when an install outgrows
    PADHOC_STORAGE=postgres. Set PADHOC_S3_* first, copy, then switch PADHOC_STORAGE."""
    from padhoc_core.storage import copy_all, make_storage

    if source == target:
        raise click.UsageError("--from and --to name the same store")
    settings = get_settings()
    configure_logging(settings.log_level)
    copied, present = copy_all(make_storage(settings, source), make_storage(settings, target))
    click.echo(f"copied {copied} files, {present} were already there")


@main.command("setup-link")
def setup_link() -> None:
    """Print a fresh one-time setup link (only while no user exists)."""
    from padhoc_core.db import get_database
    from padhoc_core.services import auth as auth_service

    settings = get_settings()

    async def run() -> str | None:
        database = get_database()
        async with database.session() as session:
            from sqlalchemy import delete

            from padhoc_core.db.models import SetupToken

            if await auth_service.count_users(session) > 0:
                return None
            await session.execute(delete(SetupToken))
            token = await auth_service.ensure_setup_token(session, settings)
            await session.commit()
            return token

    token = asyncio.run(run())
    if token is None:
        click.echo("setup is already complete; use `padhoc-server admin create` to add an admin")
        raise SystemExit(1)
    click.echo(f"{settings.base_url.rstrip('/')}/setup?token={token}")


@main.group()
def admin() -> None:
    """Manage admins from the command line."""


@admin.command("create")
@click.option("--email", prompt=True)
@click.option("--name", default="")
@click.option("--password", default=None, help="prompted when omitted")
@click.option(
    "--workspace",
    "workspace_slug",
    default=None,
    help="add to this workspace as owner (created when missing)",
)
def admin_create(email: str, name: str, password: str | None, workspace_slug: str | None) -> None:
    """Create a user with a password and make them owner of a workspace."""
    from sqlalchemy import select

    from padhoc_core.audit import Actor
    from padhoc_core.db import get_database
    from padhoc_core.db.models import Workspace
    from padhoc_core.enums import Role
    from padhoc_core.services import auth as auth_service
    from padhoc_core.services import workspaces as workspaces_service

    settings = get_settings()
    if password is None:
        password = getpass.getpass("Password: ")

    async def run() -> None:
        database = get_database()
        actor = Actor.system("cli")
        async with database.session() as session:
            user = await auth_service.get_user_by_email(session, email)
            if user is None:
                user = await auth_service.create_user(
                    session, email=email, name=name or email, password=password, actor=actor
                )
                click.echo(f"created user {user.email}")
            else:
                await auth_service.set_password(session, user, password, actor)
                click.echo(f"updated password of {user.email}")
            if workspace_slug:
                result = await session.execute(
                    select(Workspace).where(Workspace.slug == workspace_slug)
                )
                workspace = result.scalar_one_or_none()
                if workspace is None:
                    workspace = await workspaces_service.create_workspace(
                        session,
                        settings,
                        name=workspace_slug,
                        slug=workspace_slug,
                        owner=user,
                        actor=actor,
                    )
                    click.echo(f"created workspace {workspace.slug}")
                elif (
                    await workspaces_service.membership_role(session, workspace.id, user.id) is None
                ):
                    await workspaces_service.add_member(
                        session, workspace, user=user, role=Role.OWNER, actor=actor
                    )
                    click.echo(f"added as owner of {workspace.slug}")
            await session.commit()

    asyncio.run(run())


@main.command("demo-seed")
@click.option(
    "--example",
    "example_dir",
    default="examples/fanalists-demo",
    show_default=True,
    type=click.Path(path_type=Path),
)
@click.option("--source-host", default="localhost", show_default=True)
@click.option("--source-port", default=5433, show_default=True, type=int)
@click.option("--source-db", default="demo", show_default=True)
@click.option("--source-user", default="padhoc_reader", show_default=True)
@click.option("--source-password", default="reader", show_default=True)
@click.option(
    "--demo-bucket-endpoint",
    default=None,
    help="S3 endpoint for the demo 's3' destination (defaults to PADHOC_S3_ENDPOINT)",
)
@click.option("--admin-email", default="admin@example.com", show_default=True)
@click.option("--admin-password", default="padhoc-demo-password", show_default=True)
def demo_seed(
    example_dir: Path,
    source_host: str,
    source_port: int,
    source_db: str,
    source_user: str,
    source_password: str,
    demo_bucket_endpoint: str | None,
    admin_email: str,
    admin_password: str,
) -> None:
    """Create the demo workspace: admin user, template, catalog, source, destinations and tokens."""
    from padhoc_api.demo import seed

    settings = get_settings()
    configure_logging(settings.log_level)
    result = asyncio.run(
        seed(
            settings,
            example_dir=example_dir,
            source={
                "host": source_host,
                "port": source_port,
                "dbname": source_db,
                "user": source_user,
                "password": source_password,
                "sslmode": "prefer",
            },
            demo_bucket_endpoint=demo_bucket_endpoint or settings.s3_endpoint,
            admin_email=admin_email,
            admin_password=admin_password,
        )
    )
    click.echo("")
    click.echo("Demo workspace ready.")
    click.echo(f"  console:       {settings.base_url}/  (login {admin_email} / {admin_password})")
    click.echo(f"  workspace id:  {result['workspace_id']}")
    click.echo(f"  source:        {result['source_slug']}")
    click.echo(f"  agent token:   {result['agent_token']}")
    click.echo(
        f"  service token: {result['service_token']}  (destination: {result['pull_destination']})"
    )
    click.echo(f"  MCP endpoint:  {settings.base_url}/mcp   (Authorization: Bearer <agent token>)")
    logging.getLogger("padhoc").info("demo seeded")


if __name__ == "__main__":  # pragma: no cover
    main()
