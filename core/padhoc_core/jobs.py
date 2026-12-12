"""Procrastinate application and task names.

The API only *defers* jobs by name; the worker package registers the implementations. Both
share this module so the names cannot drift.
"""

from __future__ import annotations

from functools import lru_cache

from procrastinate import App, PsycopgConnector

from padhoc_core.config import get_settings

EXPORT_SNAPSHOT = "padhoc.export_snapshot"
DERIVE_SNAPSHOT = "padhoc.derive_snapshot"
RENDER_DELIVERY = "padhoc.render_delivery"
DELIVER = "padhoc.deliver"
FORWARD_NOTIFICATION = "padhoc.forward_notification"
PROCESS_DELETION_REQUEST = "padhoc.process_deletion_request"
CLEANUP = "padhoc.cleanup"
POLL_DELIVERIES = "padhoc.poll_deliveries"
RULE_APPROVALS_DIGEST = "padhoc.rule_approvals_digest"
SEND_MAGIC_LINK = "padhoc.send_magic_link"

QUEUE_EXPORTS = "exports"
QUEUE_DELIVERIES = "deliveries"
QUEUE_NOTIFICATIONS = "notifications"
QUEUE_MAINTENANCE = "maintenance"
ALL_QUEUES = [QUEUE_EXPORTS, QUEUE_DELIVERIES, QUEUE_NOTIFICATIONS, QUEUE_MAINTENANCE]


def make_app(database_url: str | None = None) -> App:
    url = database_url or get_settings().psycopg_url
    return App(
        connector=PsycopgConnector(conninfo=url),
        import_paths=["padhoc_worker.tasks"],
    )


@lru_cache(maxsize=1)
def get_app() -> App:
    return make_app()


def reset_app_cache() -> None:
    get_app.cache_clear()
