"""Data models for mail22."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


def _ts_to_dt(value: Optional[int]) -> Optional[datetime]:
    if value is None:
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


@dataclass
class Mailbox:
    """A temporary mailbox on 22.do."""

    email: str
    account: str = ""
    domain: str = ""
    type: str = ""
    time_left: Optional[int] = None  # seconds
    token: Optional[str] = None
    token_expires_at: Optional[int] = None  # unix timestamp

    @property
    def address(self) -> str:
        """Alias for ``email``."""
        return self.email

    @property
    def token_expiry(self) -> Optional[datetime]:
        return _ts_to_dt(self.token_expires_at)

    def token_is_valid(self, *, leeway: int = 30) -> bool:
        if not self.token or not self.token_expires_at:
            return False
        now = int(datetime.now(tz=timezone.utc).timestamp())
        return now < (int(self.token_expires_at) - leeway)

    @classmethod
    def from_account_payload(cls, data: dict, *, token: str | None = None, token_expires_at: int | None = None) -> "Mailbox":
        return cls(
            email=data.get("email") or "",
            account=data.get("account") or "",
            domain=data.get("domain") or "",
            type=data.get("type") or "",
            time_left=data.get("timeLeft"),
            token=token,
            token_expires_at=token_expires_at,
        )


@dataclass
class MessageSummary:
    """A message as returned by the mailbox message list."""

    message_id: str
    subject: str = ""
    from_address: str = ""
    to: str = ""
    time: Optional[int] = None
    expire_time: Optional[int] = None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def id(self) -> str:
        return self.message_id

    @property
    def received_at(self) -> Optional[datetime]:
        return _ts_to_dt(self.time)

    @property
    def expires_at(self) -> Optional[datetime]:
        return _ts_to_dt(self.expire_time)

    @classmethod
    def from_payload(cls, data: dict) -> "MessageSummary":
        return cls(
            message_id=data.get("messageId") or data.get("id") or "",
            subject=data.get("subject") or "",
            from_address=data.get("from") or "",
            to=data.get("to") or "",
            time=data.get("time"),
            expire_time=data.get("expireTime"),
            raw=data,
        )


@dataclass
class Message:
    """A message with optional fetched content.

    The 22.do web endpoint used by this library only returns metadata in the
    list response. ``content_html``/``content_text`` are populated when fetched
    via :meth:`Mail22Client.fetch_message_content`.
    """

    summary: MessageSummary
    content_html: Optional[str] = None
    content_text: Optional[str] = None
    content_url: Optional[str] = None

    @property
    def message_id(self) -> str:
        return self.summary.message_id

    @property
    def id(self) -> str:
        return self.summary.message_id

    @property
    def subject(self) -> str:
        return self.summary.subject

    @property
    def from_address(self) -> str:
        return self.summary.from_address

    @property
    def to(self) -> str:
        return self.summary.to

    @property
    def time(self) -> Optional[int]:
        return self.summary.time

    @property
    def received_at(self) -> Optional[datetime]:
        return self.summary.received_at
