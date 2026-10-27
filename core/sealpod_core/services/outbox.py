"""Transactional outbox for background jobs.

Services never defer a job directly: a job deferred inside a transaction could run before
the rows it needs are committed. Instead they queue the job on the session; the caller
commits, then flushes the outbox. Worker tasks use the same pattern.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from procrastinate import App
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("sealpod.outbox")

_KEY = "sealpod_outbox"


@dataclass(slots=True)
class PendingJob:
    task: str
    kwargs: dict[str, Any] = field(default_factory=dict)
    queue: str | None = None
    lock: str | None = None
    queueing_lock: str | None = None


def enqueue(
    session: AsyncSession,
    task: str,
    *,
    queue: str | None = None,
    lock: str | None = None,
    queueing_lock: str | None = None,
    **kwargs: Any,
) -> None:
    session.info.setdefault(_KEY, []).append(
        PendingJob(task=task, kwargs=kwargs, queue=queue, lock=lock, queueing_lock=queueing_lock)
    )


def pending(session: AsyncSession) -> list[PendingJob]:
    return list(session.info.get(_KEY, []))


async def flush(session: AsyncSession, app: App) -> int:
    """Defer every queued job. Call after ``session.commit()``."""
    jobs: list[PendingJob] = session.info.pop(_KEY, [])
    for job in jobs:
        options: dict[str, Any] = {}
        if job.queue:
            options["queue"] = job.queue
        if job.lock:
            options["lock"] = job.lock
        if job.queueing_lock:
            options["queueing_lock"] = job.queueing_lock
        try:
            await app.configure_task(job.task, **options).defer_async(**job.kwargs)
        except Exception:
            if "queueing_lock" in options:
                log.info("job %s already queued (queueing lock %s)", job.task, job.queueing_lock)
                continue
            log.exception("could not defer job %s", job.task)
    return len(jobs)
