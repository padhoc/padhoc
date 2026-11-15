"""Single-process mode: the API runs the job worker itself when PADHOC_RUN_WORKER is set."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from padhoc_api import embedded_worker
from padhoc_core.config import get_settings
from padhoc_core.jobs import ALL_QUEUES


class FakeJobs:
    """Stands in for the procrastinate app: records worker runs, fails the first ``failures``."""

    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[dict[str, Any]] = []
        self.running = asyncio.Event()
        self.cancelled = False

    @asynccontextmanager
    async def open_async(self) -> AsyncIterator[FakeJobs]:
        yield self

    async def run_worker_async(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise RuntimeError("the database went away")
        self.running.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


async def test_a_failed_worker_is_restarted() -> None:
    jobs = FakeJobs(failures=2)
    task = asyncio.create_task(
        embedded_worker.run_forever(jobs, get_settings(), first_backoff=0.01)
    )
    await asyncio.wait_for(jobs.running.wait(), 5)
    assert len(jobs.calls) == 3
    await embedded_worker.stop(task)
    assert jobs.cancelled and task.done()


async def test_the_lifespan_starts_and_stops_the_worker(databases: dict[str, str]) -> None:
    from padhoc_api.app import create_app
    from padhoc_core.db import Database
    from padhoc_core.storage import MemoryStorage

    settings = get_settings().model_copy(update={"run_worker": True, "worker_concurrency": 3})
    jobs = FakeJobs()
    app = create_app(
        settings=settings,
        database=Database(settings.sqlalchemy_url),
        storage=MemoryStorage(),
        jobs=jobs,
    )
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(jobs.running.wait(), 5)
    assert jobs.calls == [
        {
            "queues": ALL_QUEUES,
            "concurrency": 3,
            "name": "api-worker",
            "install_signal_handlers": False,
        }
    ]
    assert jobs.cancelled


async def test_without_the_setting_no_worker_runs(databases: dict[str, str]) -> None:
    from padhoc_api.app import create_app
    from padhoc_core.db import Database
    from padhoc_core.storage import MemoryStorage

    settings = get_settings()
    assert settings.run_worker is False
    jobs = FakeJobs()
    app = create_app(
        settings=settings,
        database=Database(settings.sqlalchemy_url),
        storage=MemoryStorage(),
        jobs=jobs,
    )
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
    assert jobs.calls == []
