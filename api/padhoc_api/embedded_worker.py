"""Single-process mode: the job worker shares the API's event loop (``PADHOC_RUN_WORKER``).

Small installs then need one container instead of two: one App Platform component, one
Cloudflare container. The tasks are the same ones ``padhoc-worker`` runs; heavy work already
goes to threads, so requests stay responsive while a snapshot is sealed. A worker that stops on
an error is restarted with a back-off, because in this mode nothing else would restart it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

from padhoc_core.config import Settings
from padhoc_core.jobs import ALL_QUEUES

log = logging.getLogger("padhoc.worker")

MAX_BACKOFF_SECONDS = 60.0


async def run_forever(jobs: Any, settings: Settings, *, first_backoff: float = 1.0) -> None:
    """Run the worker until cancelled; restart it after an error."""
    backoff = first_backoff
    while True:
        try:
            await jobs.run_worker_async(
                queues=ALL_QUEUES,
                concurrency=settings.worker_concurrency,
                name="api-worker",
                install_signal_handlers=False,
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("the job worker stopped; restarting in %.0f s", backoff)
        else:
            return
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)


def start(jobs: Any, settings: Settings) -> asyncio.Task[None]:
    log.info(
        "running the job worker in this process on %s (concurrency %s)",
        ", ".join(ALL_QUEUES),
        settings.worker_concurrency,
    )
    return asyncio.create_task(run_forever(jobs, settings), name="padhoc-embedded-worker")


async def stop(task: asyncio.Task[None]) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
