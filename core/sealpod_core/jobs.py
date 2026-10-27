"""Procrastinate application and task names.

The API only *defers* jobs by name; the worker package registers the implementations. Both
share this module so the names cannot drift.
"""

from __future__ import annotations

from functools import lru_cache

from procrastinate import App, PsycopgConnector

from sealpod_core.config import get_settings

EXPORT_SNAPSHOT = "sealpod.export_snapshot"
DERIVE_SNAPSHOT = "sealpod.derive_snapshot"
DELIVER = "sealpod.deliver"
FORWARD_NOTIFICATION = "sealpod.forward_notification"
PROCESS_DELETION_REQUEST = "sealpod.process_deletion_request"
CLEANUP = "sealpod.cleanup"
POLL_DELIVERIES = "sealpod.poll_deliveries"

QUEUE_EXPORTS = "exports"
QUEUE_DELIVERIES = "deliveries"
QUEUE_NOTIFICATIONS = "notifications"
QUEUE_MAINTENANCE = "maintenance"


def make_app(database_url: str | None = None) -> App:
    url = database_url or get_settings().psycopg_url
    return App(
        connector=PsycopgConnector(conninfo=url),
        import_paths=["sealpod_worker.tasks"],
    )


@lru_cache(maxsize=1)
def get_app() -> App:
    return make_app()


def reset_app_cache() -> None:
    get_app.cache_clear()
