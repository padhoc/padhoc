"""``sealpod-worker``: run the job worker (all queues by default)."""

from __future__ import annotations

import argparse
import logging

from sealpod_core.config import get_settings
from sealpod_core.jobs import (
    QUEUE_DELIVERIES,
    QUEUE_EXPORTS,
    QUEUE_MAINTENANCE,
    QUEUE_NOTIFICATIONS,
)
from sealpod_core.logging import configure_logging

ALL_QUEUES = [QUEUE_EXPORTS, QUEUE_DELIVERIES, QUEUE_NOTIFICATIONS, QUEUE_MAINTENANCE]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sealpod-worker", description="Sealpod background worker")
    parser.add_argument(
        "--queues", default=",".join(ALL_QUEUES), help="comma-separated queues to listen on"
    )
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--name", default=None)
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    log = logging.getLogger("sealpod.worker")

    from sealpod_worker.tasks import app  # registers the tasks

    queues = [q.strip() for q in args.queues.split(",") if q.strip()]
    log.info("worker starting on queues %s (concurrency %s)", queues, args.concurrency)
    app.run_worker(
        queues=queues, concurrency=args.concurrency, name=args.name, install_signal_handlers=True
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
