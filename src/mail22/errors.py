"""Exceptions raised by :mod:`mail22`."""

from __future__ import annotations

import builtins
from typing import Any


class Mail22Error(Exception):
    """Base exception for all mail22 errors."""


class APIError(Mail22Error):
    """Raised when 22.do returns an unexpected or error response.

    Attributes:
        status_code: HTTP status code, when available.
        payload: Raw response payload/text for debugging.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}({str(self)!r}, status_code={self.status_code!r})"


class AuthenticationError(Mail22Error):
    """Raised when a mailbox token cannot be obtained or is rejected."""


class NotFoundError(APIError):
    """Raised when a requested message/resource does not exist."""


class TimeoutError(Mail22Error, builtins.TimeoutError):
    """Raised when :meth:`mail22.Mail22Client.wait_for_message` times out."""


__all__ = [
    "Mail22Error",
    "APIError",
    "AuthenticationError",
    "NotFoundError",
    "TimeoutError",
]
