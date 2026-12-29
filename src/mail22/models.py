"""Typed models returned by :class:`mail22.Mail22Client`."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _ts_to_dt(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)  # type: ignore[arg-type]
    except (TypeError, ValueError, OSError):
        return None


@dataclass(slots=True)
class Mailbox:
    """A temporary mailbox on 22.do.

    Attributes:
        email: Full mailbox address.
        account: Local part (without domain).
        domain: Domain part.
        type: Mailbox type as reported by 22.do (e.g. ``"domain"``).
        time_left: Remaining mailbox lifetime in seconds, when known.
        token: JWT token used for authenticated mailbox actions.
        token_expires_at: Unix timestamp when ``token`` expires.
    """

    email: str
    account: str = ""
    domain: str = ""
    type: str = ""
    time_left: int | None = None
    token: str | None = None
    token_expires_at: int | None = None

    @property
    def address(self) -> str:
        """Alias for :attr:`email`."""
        return self.email

    @property
    def token_expiry(self) -> datetime | None:
        """Token expiry as an aware UTC datetime."""
        return _ts_to_dt(self.token_expires_at)

    def token_is_valid(self, *, leeway: int = 30) -> bool:
        """Return ``True`` if the token exists and is not near expiry."""
        if not self.token or not self.token_expires_at:
            return False
        now = int(datetime.now(tz=timezone.utc).timestamp())
        return now < (int(self.token_expires_at) - leeway)

    @classmethod
    def from_account_payload(
        cls,
        data: dict[str, Any],
        *,
        token: str | None = None,
        token_expires_at: int | None = None,
    ) -> Mailbox:
        """Build a mailbox from a ``/action/mailbox/account`` payload."""
        time_left = data.get("timeLeft")
        return cls(
            email=str(data.get("email") or ""),
            account=str(data.get("account") or ""),
            domain=str(data.get("domain") or ""),
            type=str(data.get("type") or ""),
            time_left=int(time_left) if isinstance(time_left, (int, float)) else None,
            token=token,
            token_expires_at=token_expires_at,
        )


@dataclass(slots=True)
class MessageSummary:
    """Message metadata returned by the inbox list endpoint.

    Attributes:
        message_id: Opaque message identifier used by 22.do.
        subject: Message subject.
        from_address: Sender display/value as returned by 22.do.
        to: Recipient address.
        time: Unix timestamp when the message was received.
        expire_time: Unix timestamp when the message expires.
        raw: Original payload for forward compatibility.
    """

    message_id: str
    subject: str = ""
    from_address: str = ""
    to: str = ""
    time: int | None = None
    expire_time: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def id(self) -> str:
        """Alias for :attr:`message_id`."""
        return self.message_id

    @property
    def received_at(self) -> datetime | None:
        """Receive time as an aware UTC datetime."""
        return _ts_to_dt(self.time)

    @property
    def expires_at(self) -> datetime | None:
        """Expiry time as an aware UTC datetime."""
        return _ts_to_dt(self.expire_time)

    @classmethod
    def from_payload(cls, data: dict[str, Any]) -> MessageSummary:
        """Build a summary from an inbox list item."""
        return cls(
            message_id=str(data.get("messageId") or data.get("id") or ""),
            subject=str(data.get("subject") or ""),
            from_address=str(data.get("from") or ""),
            to=str(data.get("to") or ""),
            time=int(data["time"]) if isinstance(data.get("time"), (int, float)) else None,
            expire_time=(
                int(data["expireTime"])
                if isinstance(data.get("expireTime"), (int, float))
                else None
            ),
            raw=dict(data),
        )


@dataclass(slots=True)
class Message:
    """A mailbox message.

    The list endpoint provides metadata only. Use
    :meth:`mail22.Mail22Client.fetch_message_content` to populate
    :attr:`content_html` / :attr:`content_text`.
    """

    summary: MessageSummary
    content_html: str | None = None
    content_text: str | None = None
    content_url: str | None = None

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
    def time(self) -> int | None:
        return self.summary.time

    @property
    def received_at(self) -> datetime | None:
        return self.summary.received_at

    @property
    def raw(self) -> dict[str, Any]:
        return self.summary.raw


__all__ = ["Mailbox", "MessageSummary", "Message"]
