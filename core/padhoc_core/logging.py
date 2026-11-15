"""Logging setup shared by the API and the worker. Plain lines by default, JSON when
``PADHOC_LOG_FORMAT=json``. Login and approval links are never logged; the one-time setup
link is the single exception, by design."""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import UTC, datetime

_FEED_SECRET = re.compile(r"^(/api/v1/feeds/)[^/?]+")


def redact_request_path(path: str) -> str:
    """What the access log may show of a request: no query string (signed file links, login
    and setup tokens) and no feed secret."""
    path, _, query = path.partition("?")
    return _FEED_SECRET.sub(r"\1…", path) + ("?…" if query else "")


class RedactAccessLog(logging.Filter):
    """uvicorn logs every request line as (client, method, path, version, status)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], redact_request_path(args[2]), *args[3:])
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    if os.environ.get("PADHOC_LOG_FORMAT", "").lower() == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper() if level.upper() != "TRACE" else "DEBUG")
    for noisy in ("botocore", "boto3", "urllib3", "httpcore", "httpx", "aiosmtplib"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.getLogger("procrastinate").setLevel(logging.INFO)
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactAccessLog) for f in access.filters):
        access.addFilter(RedactAccessLog())
