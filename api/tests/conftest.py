"""API test harness: a real Postgres (metadata + a demo source database), in-memory object
storage and an in-memory job queue drained on demand. Needs ``PADHOC_TEST_DATABASE_URL``
(default: the dev compose Postgres); tests are skipped when it is unreachable."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from procrastinate.testing import InMemoryConnector

from padhoc_core.crypto import generate_master_key

ROOT = Path(__file__).resolve().parents[2]
TEST_DB = os.environ.get(
    "PADHOC_TEST_DATABASE_URL", "postgresql://padhoc:padhoc@localhost:5433/padhoc_test"
)
DEMO_DB = TEST_DB.rsplit("/", 1)[0] + "/padhoc_test_demo"

os.environ["PADHOC_DATABASE_URL"] = TEST_DB
os.environ.setdefault("PADHOC_MASTER_KEY", generate_master_key())
os.environ.setdefault("PADHOC_S3_ENDPOINT", "http://memory.invalid")
os.environ.setdefault("PADHOC_S3_BUCKET", "memory")
os.environ.setdefault("PADHOC_S3_ACCESS_KEY", "x")
os.environ.setdefault("PADHOC_S3_SECRET_KEY", "x")
os.environ.setdefault("PADHOC_BASE_URL", "http://test")
os.environ.setdefault("PADHOC_ENVIRONMENT", "test")
os.environ.setdefault("PADHOC_K_ANONYMITY", "5")
os.environ.setdefault("PADHOC_PREVIEW_SAMPLE_ROWS", "1000")
os.environ.setdefault("PADHOC_LOG_LEVEL", "WARNING")

import logging  # noqa: E402

logging.getLogger("procrastinate").setLevel(logging.WARNING)


def _maintenance_url(url: str) -> str:
    return url.rsplit("/", 1)[0] + "/postgres"


def _dbname(url: str) -> str:
    return url.rsplit("/", 1)[1]


def _recreate(url: str) -> None:
    with psycopg.connect(_maintenance_url(url), autocommit=True) as connection:
        name = _dbname(url)
        connection.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        connection.execute(f'CREATE DATABASE "{name}"')


def _load_demo(url: str) -> None:
    sql = (ROOT / "examples" / "fanalists-demo" / "sql" / "01_demo_schema.sql").read_text("utf-8")
    sql = re.sub(r"^CREATE DATABASE demo;\s*$", "", sql, flags=re.MULTILINE)
    sql = re.sub(r"^\\connect demo\s*$", "", sql, flags=re.MULTILINE)
    with psycopg.connect(url, autocommit=True) as connection:
        connection.execute(sql)


@pytest.fixture(scope="session")
def databases() -> dict[str, str]:
    try:
        with psycopg.connect(_maintenance_url(TEST_DB), connect_timeout=3):
            pass
    except psycopg.OperationalError as exc:
        pytest.skip(f"Postgres not reachable at {TEST_DB}: {exc}")
    _recreate(TEST_DB)
    _recreate(DEMO_DB)
    _load_demo(DEMO_DB)
    from padhoc_core.db.migrate import upgrade

    upgrade(TEST_DB.replace("postgresql://", "postgresql+psycopg://"))
    return {"metadata": TEST_DB, "demo": DEMO_DB}


@pytest.fixture(scope="session")
def demo_connection(databases: dict[str, str]) -> dict[str, Any]:
    """The demo source as a deployment sets it up: its own read-only role, never Padhoc's, which
    a source may not use on Padhoc's server."""
    info = psycopg.conninfo.conninfo_to_dict(databases["demo"])
    return {
        "host": info.get("host", "localhost"),
        "port": int(info.get("port", 5432)),
        "dbname": info["dbname"],
        "user": "padhoc_reader",
        "password": "reader",
        "sslmode": "prefer",
    }


class World:
    """Everything a test needs: the app, an HTTP client, storage, and a way to run jobs."""

    def __init__(
        self, app: Any, client: httpx.AsyncClient, storage: Any, jobs: Any, setup_token: str
    ) -> None:
        self.app = app
        self.client = client
        self.storage = storage
        self.jobs = jobs
        self.setup_token = setup_token

    async def drain(self) -> None:
        """Run every queued job to completion (exports, deliveries, notifications, cleanup)."""
        await self.jobs.run_worker_async(wait=False, install_signal_handlers=False)

    def agent(self, token: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        )


@pytest.fixture(scope="session")
async def world(databases: dict[str, str]) -> AsyncIterator[World]:
    from padhoc_core.config import get_settings, reset_settings_cache
    from padhoc_core.db.engine import get_database, reset_database_cache
    from padhoc_core.jobs import reset_app_cache
    from padhoc_core.services import auth as auth_service
    from padhoc_core.storage import MemoryStorage, set_storage

    reset_settings_cache()
    reset_database_cache()
    reset_app_cache()
    settings = get_settings()
    database = get_database()
    storage = MemoryStorage()
    set_storage(storage)

    import padhoc_worker.tasks as tasks
    from padhoc_worker.runtime import runtime

    async with database.session() as session:
        setup_token = await auth_service.ensure_setup_token(session, settings)
        await session.commit()
    assert setup_token

    with tasks.app.replace_connector(InMemoryConnector()) as jobs:
        runtime.reset(settings=settings, db=database, storage=storage, app=jobs)
        from padhoc_api.app import create_app

        app = create_app(settings=settings, database=database, storage=storage, jobs=jobs)
        ready, stop = asyncio.Event(), asyncio.Event()

        async def run_lifespan() -> None:
            # Enter and exit the lifespan in one task: anyio cancel scopes must not cross tasks,
            # and pytest-asyncio tears session fixtures down in a different task.
            async with app.router.lifespan_context(app):
                ready.set()
                await stop.wait()

        lifespan_task = asyncio.create_task(run_lifespan())
        await ready.wait()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                yield World(app, client, storage, jobs, setup_token)
        finally:
            stop.set()
            await lifespan_task


# Imported last: ``flows`` imports this module for ROOT and World.
from .flows import setup  # noqa: E402, F401
