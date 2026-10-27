"""Run Alembic migrations and the procrastinate schema programmatically."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from sealpod_core.jobs import make_app

log = logging.getLogger("sealpod.migrate")

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def alembic_config(sqlalchemy_url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", sqlalchemy_url)
    config.set_main_option("file_template", "%%(year)d%%(month).2d%%(day).2d_%%(rev)s_%%(slug)s")
    return config


def upgrade(sqlalchemy_url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(sqlalchemy_url), revision)


def revision(sqlalchemy_url: str, message: str) -> None:
    command.revision(alembic_config(sqlalchemy_url), message=message, autogenerate=True)


async def apply_procrastinate_schema(sqlalchemy_url: str, psycopg_url: str) -> None:
    engine = create_async_engine(sqlalchemy_url)
    try:
        async with engine.connect() as connection:
            result = await connection.execute(
                text("SELECT to_regclass('public.procrastinate_jobs')")
            )
            exists = result.scalar_one() is not None
    finally:
        await engine.dispose()
    if exists:
        return
    app = make_app(psycopg_url)
    async with app.open_async():
        await app.schema_manager.apply_schema_async()
    log.info("applied procrastinate schema")


def migrate_all(sqlalchemy_url: str, psycopg_url: str) -> None:
    upgrade(sqlalchemy_url)
    asyncio.run(apply_procrastinate_schema(sqlalchemy_url, psycopg_url))
