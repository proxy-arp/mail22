"""Core client for 22.do temporary mailboxes.

This client uses the public web endpoints used by the 22.do website:

- POST /action/mailbox/applyToken  -> obtain a mailbox token (JWT)
- POST /action/mailbox/account     -> resolve/normalize mailbox info
- POST /action/mailbox/message     -> list messages (requires Bearer token)
- POST /action/mailbox/change      -> switch to a new random mailbox
- POST /action/mailbox/delay       -> extend mailbox lifetime
- POST /action/mailbox/delete      -> delete mailbox
- POST /action/mailbox/deleteMessage -> delete a message (Bearer token)
- GET  /action/mailbox/stream      -> Server-Sent Events for new mail

No 22.do API key is required.
"""

from __future__ import annotations

import json
import secrets
import string
import time
from typing import Callable, Iterator, Optional

import requests

from .errors import APIError, AuthenticationError, NotFoundError
from .models import Mailbox, Message, MessageSummary

DEFAULT_BASE_URL = "https://22.do"
DEFAULT_DOMAINS = [
    "linshiyou.com",
    "colabeta.com",
    "youxiang.dev",
    "colaname.com",
    "usdtbeta.com",
    "tnbeta.com",
    "fft.edu.do",
]


def _random_local_part(length: int = 16) -> str:
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _clean_email(email: str) -> str:
    if "@" not in email:
        return email.strip().lower()
    local, domain = email.rsplit("@", 1)
    local = local.split("+", 1)[0]
    return f"{local.strip().lower()}@{domain.strip().lower()}"


class Mail22Client:
    """Client for interacting with 22.do temporary mailboxes.

    Parameters
    ----------
    base_url:
        Base URL for the 22.do site. Defaults to ``https://22.do``.
    timeout:
        Default request timeout in seconds.
    session:
        Optional ``requests.Session`` to use.
    user_agent:
        User-Agent header sent to 22.do.
    uuid:
        Stable device identifier used by 22.do to issue mailbox tokens.
        If omitted, a random 32-hex string is generated.
    domains:
        Domain list used by :meth:`random_email`. By default a built-in
        list (mirroring the 22.do front page at the time of writing) is used.
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 20.0,
        session: Optional[requests.Session] = None,
        user_agent: str = "mail22-python/0.1.0 (+https://22.do/)",
        uuid: Optional[str] = None,
        domains: Optional[list[str]] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.uuid = uuid or secrets.token_hex(16)
        self.domains = list(domains) if domains else list(DEFAULT_DOMAINS)
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "application/json, text/plain, */*",
                "Origin": self.base_url,
                "Referer": self.base_url + "/inbox",
            }
        )

    # --- low-level helpers -------------------------------------------------

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return self.base_url + (path if path.startswith("/") else "/" + path)

    def _post_json(self, path: str, payload: dict, *, token: Optional[str] = None) -> dict:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        resp = self.session.post(self._url(path), json=payload, headers=headers, timeout=self.timeout)
        return self._parse_response(resp)

    def _get(self, path: str, *, params: Optional[dict] = None, token: Optional[str] = None, stream: bool = False):
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        resp = self.session.get(self._url(path), params=params, headers=headers, timeout=self.timeout, stream=stream)
        if stream:
            return resp
        return self._parse_response(resp)

    def _parse_response(self, resp: requests.Response):
        content_type = resp.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                data = resp.json()
            except ValueError as e:
                raise APIError(f"Invalid JSON response ({resp.status_code})", status_code=resp.status_code) from e
        else:
            # Some endpoints return HTML on error.
            text = resp.text
            if resp.status_code == 404:
                raise NotFoundError("Resource not found", status_code=404, payload=text[:500])
            raise APIError(
                f"Unexpected response ({resp.status_code}, content-type={content_type!r})",
                status_code=resp.status_code,
                payload=text[:500],
            )

        # Error shapes seen: {"status":false,...} or {"code":404,"msg":...}
        if isinstance(data, dict):
            if data.get("status") is False or (isinstance(data.get("code"), int) and data.get("code") >= 400):
                msg = data.get("msg") or data.get("message") or data.get("error") or "Request failed"
                code = data.get("code") if isinstance(data.get("code"), int) else resp.status_code
                if code == 404:
                    raise NotFoundError(str(msg), status_code=code, payload=data)
                raise APIError(str(msg), status_code=code, payload=data)
        if resp.status_code >= 400:
            raise APIError(f"HTTP {resp.status_code}", status_code=resp.status_code, payload=data)
        return data

    # --- mailbox operations ------------------------------------------------

    def random_email(self, *, domain: Optional[str] = None, local_part: Optional[str] = None) -> str:
        """Generate a random mailbox address using known 22.do domains."""
        domain = domain or secrets.choice(self.domains)
        local_part = local_part or _random_local_part()
        return f"{local_part}@{domain}"

    def normalize_email(self, email: str) -> str:
        """Normalize an email like the 22.do frontend does (remove +tag)."""
        return _clean_email(email)

    def apply_token(self, email: str) -> dict:
        """Request a mailbox token for *email*.

        Returns the raw API payload (contains ``data.token`` and
        ``data.expireTime``).
        """
        payload = {"email": email, "uuid": self.uuid}
        data = self._post_json("/action/mailbox/applyToken", payload)
        if not isinstance(data, dict) or not data.get("status"):
            raise AuthenticationError(f"Failed to obtain mailbox token: {data!r}")
        return data

    def ensure_token(self, mailbox: Mailbox) -> Mailbox:
        """Ensure *mailbox* has a valid token, refreshing if needed."""
        if mailbox.token_is_valid():
            return mailbox
        data = self.apply_token(mailbox.email)
        token_data = data.get("data") or {}
        mailbox.token = token_data.get("token")
        mailbox.token_expires_at = token_data.get("expireTime")
        if not mailbox.token:
            raise AuthenticationError("applyToken returned no token")
        return mailbox

    def get_account(self, email: str) -> Mailbox:
        """Resolve mailbox info for *email* (does not require a token)."""
        data = self._post_json("/action/mailbox/account", {"email": email})
        account = (data or {}).get("data") or {}
        if not account.get("email"):
            raise APIError("account response missing email", payload=data)
        return Mailbox.from_account_payload(account)

    def create_mailbox(self, email: Optional[str] = None, *, domain: Optional[str] = None) -> Mailbox:
        """Create/attach a mailbox.

        22.do mailboxes are ephemeral and effectively exist when addressed.
        This method resolves the address, obtains a token, and returns a ready
        :class:`Mailbox` instance.

        Parameters
        ----------
        email:
            Full email address to use. If omitted, a random one is generated.
        domain:
            Domain to use when generating a random address.
        """
        email = email or self.random_email(domain=domain)
        mailbox = self.get_account(email)
        self.ensure_token(mailbox)
        return mailbox

    def change_mailbox(self, mailbox: Mailbox) -> Mailbox:
        """Switch to a new random mailbox (server-chosen address)."""
        data = self._post_json("/action/mailbox/change", {"email": mailbox.email})
        account = (data or {}).get("data") or {}
        new_mailbox = Mailbox.from_account_payload(account)
        # Token is per clean account; refresh for the new mailbox.
        self.ensure_token(new_mailbox)
        return new_mailbox

    def delay_mailbox(self, mailbox: Mailbox) -> int:
        """Extend mailbox lifetime. Returns remaining time in seconds."""
        data = self._post_json("/action/mailbox/delay", {"email": mailbox.email})
        time_left = ((data or {}).get("data") or {}).get("timeLeft")
        if isinstance(time_left, int):
            mailbox.time_left = time_left
        return int(time_left or 0)

    def delete_mailbox(self, mailbox: Mailbox, *, language: str = "en-US") -> dict:
        """Delete a mailbox. Returns the raw API response."""
        return self._post_json("/action/mailbox/delete", {"email": mailbox.email, "language": language})

    # --- messages ----------------------------------------------------------

    def list_messages(self, mailbox: Mailbox, *, since: int = 0, ensure_auth: bool = True) -> list[MessageSummary]:
        """List messages for *mailbox*.

        Parameters
        ----------
        since:
            Unix timestamp. When > 0, only messages received after this time
            are returned by the server.
        ensure_auth:
            Automatically refresh the mailbox token when missing/expired.
        """
        if ensure_auth:
            self.ensure_token(mailbox)
        data = self._post_json(
            "/action/mailbox/message",
            {"email": mailbox.email, "lastime": int(since)},
            token=mailbox.token,
        )
        items = (data or {}).get("data") or []
        if not isinstance(items, list):
            raise APIError("Unexpected message list payload", payload=data)
        return [MessageSummary.from_payload(item) for item in items if isinstance(item, dict)]

    def get_message(self, message_or_id: MessageSummary | Message | str, *, mailbox: Optional[Mailbox] = None) -> Message:
        """Return a :class:`Message`.

        The 22.do web endpoint exposes message metadata via the list endpoint.
        This method normalizes the input to a :class:`Message`. To fetch the
        message HTML from the public content page, use
        :meth:`fetch_message_content`.
        """
        if isinstance(message_or_id, Message):
            return message_or_id
        if isinstance(message_or_id, MessageSummary):
            return Message(summary=message_or_id)
        if not isinstance(message_or_id, str):
            raise TypeError("message_or_id must be Message, MessageSummary, or str")
        if mailbox is None:
            raise ValueError("mailbox is required when resolving a message by id")
        for msg in self.list_messages(mailbox):
            if msg.message_id == message_or_id:
                return Message(summary=msg)
        raise NotFoundError(f"Message not found: {message_or_id}")

    def fetch_message_content(self, message: Message | MessageSummary | str) -> Message:
        """Fetch message content from the public ``/content/{messageId}`` page.

        Note: this endpoint is public in the web UI. Availability may depend on
        22.do's current behavior.
        """
        msg = message if isinstance(message, Message) else self._coerce_message(message)
        url = self._url(f"/content/{msg.message_id}")
        resp = self.session.get(url, timeout=self.timeout)
        if resp.status_code == 404:
            raise NotFoundError(f"Message content not found: {msg.message_id}", status_code=404)
        resp.raise_for_status()
        msg.content_html = resp.text
        msg.content_url = url
        msg.content_text = _html_to_text(resp.text)
        return msg

    def _coerce_message(self, message: MessageSummary | str) -> Message:
        if isinstance(message, Message):
            return message
        if isinstance(message, MessageSummary):
            return Message(summary=message)
        if isinstance(message, str):
            return Message(summary=MessageSummary(message_id=message))
        raise TypeError("message must be Message, MessageSummary, or messageId str")

    def delete_message(self, mailbox: Mailbox, message_or_id: MessageSummary | Message | str) -> dict:
        """Delete a message from a mailbox."""
        self.ensure_token(mailbox)
        message_id = message_or_id.message_id if isinstance(message_or_id, (Message, MessageSummary)) else str(message_or_id)
        return self._post_json(
            "/action/mailbox/deleteMessage",
            {"messageId": message_id},
            token=mailbox.token,
        )

    def wait_for_message(
        self,
        mailbox: Mailbox,
        *,
        timeout: float = 120.0,
        interval: float = 5.0,
        since: int = 0,
        predicate: Optional[Callable[[MessageSummary], bool]] = None,
    ) -> MessageSummary:
        """Poll until a matching message arrives.

        Parameters
        ----------
        timeout:
            Maximum seconds to wait.
        interval:
            Poll interval in seconds.
        since:
            Only consider messages newer than this unix timestamp.
        predicate:
            Optional filter function. When provided, the first message for
            which it returns ``True`` is returned.
        """
        deadline = time.monotonic() + timeout
        seen: set[str] = set()
        last_seen = int(since)
        while True:
            messages = self.list_messages(mailbox, since=last_seen)
            # API returns newest first; iterate oldest->newest for stable behavior.
            for msg in reversed(messages):
                if msg.message_id in seen:
                    continue
                seen.add(msg.message_id)
                if msg.time and msg.time > last_seen:
                    last_seen = msg.time
                if predicate is None or predicate(msg):
                    return msg
            if time.monotonic() >= deadline:
                raise TimeoutError(f"No matching message received within {timeout} seconds")
            time.sleep(interval)

    def stream_events(self, mailbox: Mailbox, *, ensure_auth: bool = True) -> Iterator[dict]:
        """Yield raw SSE events from ``/action/mailbox/stream``.

        This is a low-level generator. Each yielded item is a dict with
        ``event`` and ``data`` keys. The stream is infinite unless the server
        closes it or the caller stops iterating.
        """
        if ensure_auth:
            self.ensure_token(mailbox)
        params = {"email": mailbox.email, "token": mailbox.token}
        resp = self._get("/action/mailbox/stream", params=params, stream=True)
        if resp.status_code >= 400:
            raise APIError(f"Stream request failed ({resp.status_code})", status_code=resp.status_code)
        event_name = "message"
        data_lines: list[str] = []
        for raw_line in resp.iter_lines(decode_unicode=True):
            if raw_line is None:
                continue
            line = raw_line.rstrip("\r")
            if line == "":
                if data_lines:
                    data = "\n".join(data_lines)
                    yield {"event": event_name, "data": _maybe_json(data)}
                event_name = "message"
                data_lines = []
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[len("event:"):].strip() or "message"
                continue
            if line.startswith("data:"):
                data_lines.append(line[len("data:"):].lstrip())
                continue
        # Flush trailing event.
        if data_lines:
            yield {"event": event_name, "data": _maybe_json("\n".join(data_lines))}


def _maybe_json(value: str):
    try:
        return json.loads(value)
    except Exception:
        return value


def _html_to_text(html: str) -> str:
    """Very small HTML-to-text fallback (no external deps)."""
    import re

    text = re.sub(r"(?is)<(script|style).*?>.*?(</\1>)", "", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|tr|li|h[1-6]|table)>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    # basic entity decoding
    replacements = {
        "&nbsp;": " ",
        "&amp;": "&",
        "&lt;": "<",
        "&gt;": ">",
        "&quot;": '"',
        "&#039;": "'",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    # collapse whitespace
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)
