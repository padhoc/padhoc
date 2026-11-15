"""The access log never shows a link that works: no query strings, no feed secrets."""

from __future__ import annotations

import logging

from padhoc_core.logging import RedactAccessLog, redact_request_path


def test_paths_lose_their_secrets() -> None:
    assert redact_request_path("/api/v1/files/ws/1/data.csv?expires=1&signature=abc") == (
        "/api/v1/files/ws/1/data.csv?…"
    )
    assert redact_request_path("/api/v1/feeds/s3cr3t/weekly.csv") == "/api/v1/feeds/…/weekly.csv"
    assert redact_request_path("/setup?token=abc") == "/setup?…"
    assert redact_request_path("/api/v1/snapshots") == "/api/v1/snapshots"


def test_the_filter_rewrites_uvicorn_access_records() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("10.0.0.1:5000", "GET", "/api/v1/feeds/s3cr3t/list.csv?x=1", "1.1", 200),
        None,
    )
    assert RedactAccessLog().filter(record)
    assert record.getMessage() == '10.0.0.1:5000 - "GET /api/v1/feeds/…/list.csv?… HTTP/1.1" 200'
