"""Application errors with stable machine-readable codes.

Every error an agent can run into has a ``code`` it can branch on and a ``message`` a human
can read. The API maps these to ``{"error": {"code", "message", "details"}}`` with the HTTP
status below; the MCP server returns the same structure as a tool error.
"""

from __future__ import annotations

from typing import Any


class PadhocError(Exception):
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


class NotFound(PadhocError):
    status = 404
    code = "not_found"


class Unauthorized(PadhocError):
    status = 401
    code = "unauthorized"


class Forbidden(PadhocError):
    status = 403
    code = "forbidden"


class Conflict(PadhocError):
    status = 409
    code = "conflict"


class ValidationFailed(PadhocError):
    status = 422
    code = "validation_failed"


class QueryRejected(PadhocError):
    """The SQL did not pass the structural checks. ``details`` lists every problem."""

    status = 422
    code = "query_rejected"


class RowLimitExceeded(PadhocError):
    status = 422
    code = "row_limit_exceeded"


class RateLimited(PadhocError):
    status = 429
    code = "rate_limited"


class SourceUnavailable(PadhocError):
    status = 502
    code = "source_unavailable"


class DestinationError(PadhocError):
    status = 502
    code = "destination_error"


class InvalidState(PadhocError):
    status = 409
    code = "invalid_state"
