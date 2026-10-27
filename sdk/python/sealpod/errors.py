"""Exceptions raised by the SDK."""


class SealpodError(Exception):
    """Base class for all SDK errors."""


class VerificationError(SealpodError):
    """A hash, fingerprint or signature did not match. Nothing was returned."""


class ApiError(SealpodError):
    """The Sealpod API returned an error response."""

    def __init__(self, status: int, code: str, message: str, details: object = None) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.details = details
