"""Exceptions raised by mail22."""


class Mail22Error(Exception):
    """Base error for mail22."""


class APIError(Mail22Error):
    """Raised when the 22.do web endpoint returns an error response."""

    def __init__(self, message: str, *, status_code: int | None = None, payload=None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


class AuthenticationError(Mail22Error):
    """Raised when a mailbox token cannot be obtained or is invalid."""


class NotFoundError(APIError):
    """Raised when a requested resource was not found."""
