"""Application errors with stable machine-readable codes.

Every error an agent can run into has a ``code`` it can branch on and a ``message`` a human
can read. The API maps these to ``{"error": {"code", "message", "details"}}`` with the HTTP
status below; the MCP server returns the same structure as a tool error.
"""

from __future__ import annotations

from typing import Any


class SealpodError(Exception):
    status: int = 400
    code: str = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Any = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status is not None:
            self.status = status
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            body["details"] = self.details
        return body


class NotFound(SealpodError):
    status = 404
    code = "not_found"


class Unauthorized(SealpodError):
    status = 401
    code = "unauthorized"


class Forbidden(SealpodError):
    status = 403
    code = "forbidden"


class Conflict(SealpodError):
    status = 409
    code = "conflict"


class ValidationFailed(SealpodError):
    status = 422
    code = "validation_failed"


class QueryRejected(SealpodError):
    """The SQL did not pass the structural checks. ``details`` lists every problem."""

    status = 422
    code = "query_rejected"


class RowLimitExceeded(SealpodError):
    status = 422
    code = "row_limit_exceeded"


class RateLimited(SealpodError):
    status = 429
    code = "rate_limited"


class SourceUnavailable(SealpodError):
    status = 502
    code = "source_unavailable"


class DestinationError(SealpodError):
    status = 502
    code = "destination_error"


class InvalidState(SealpodError):
    status = 409
    code = "invalid_state"
