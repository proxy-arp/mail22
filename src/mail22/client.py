"""HTTP client for 22.do temporary mailboxes.

This module implements an unofficial client for the public web endpoints used by
https://22.do/. It does **not** use the official 22.do API (which requires an
API key).

The implementation is based on observed browser traffic from the 22.do inbox
page. Endpoints may change without notice.
"""

from __future__ import annotations

import json
import re
import secrets
import string
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from html.parser import HTMLParser
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

import requests

from ._version import __version__
from .errors import APIError, AuthenticationError, NotFoundError
from .errors import TimeoutError as WaitTimeoutError
from .models import Mailbox, Message, MessageSummary

DEFAULT_BASE_URL = "https://22.do"

_DEFAULT_USER_AGENT = f"mail22/{__version__} (+https://github.com/proxy-arp/mail22)"
# The /inbox page embeds the live domain list as ``const serverDomains = [...]``.
_SERVER_DOMAINS_RE = re.compile(r"\bserverDomains\s*=\s*(\[[^\]]*\])")
_DOMAIN_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}")
_GMAIL_DOMAINS = ("gmail.com", "googlemail.com")
_MICROSOFT_DOMAINS = ("outlook.com", "hotmail.com")
_ALIAS_GENERATION_ATTEMPTS = 6
_PROVIDER_DOMAINS = {
    "gmail": _GMAIL_DOMAINS,
    "microsoft": _MICROSOFT_DOMAINS,
    "outlook": ("outlook.com",),
    "hotmail": ("hotmail.com",),
}
Provider = Literal["22do", "gmail", "microsoft", "outlook", "hotmail"]


def _validate_mailbox_count(count: int) -> None:
    if isinstance(count, bool) or not isinstance(count, int):
        raise TypeError("count must be an integer")
    if count < 1:
        raise ValueError("count must be >= 1")


def _random_local_part(length: int = 16) -> str:
    if length < 1:
        raise ValueError("length must be >= 1")
    alphabet = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _normalize_email(email: str) -> str:
    value = email.strip().lower()
    if "@" not in value:
        raise ValueError(f"Invalid email address: {email!r}")
    local, domain = value.rsplit("@", 1)
    local = local.strip()
    domain = domain.strip()
    if domain not in _GMAIL_DOMAINS and domain not in _MICROSOFT_DOMAINS:
        local = local.split("+", 1)[0]
    if not local or "@" in local or "." not in domain or any(c.isspace() for c in local + domain):
        raise ValueError(f"Invalid email address: {email!r}")
    return f"{local}@{domain}"


def _clean_domains(domains: Iterable[object]) -> tuple[str, ...]:
    """Normalize domains, dropping invalid entries and duplicates."""
    cleaned: list[str] = []
    for domain in domains:
        if not isinstance(domain, str):
            continue
        value = domain.strip().lower().removeprefix("@")
        if len(value) <= 253 and _DOMAIN_RE.fullmatch(value):
            cleaned.append(value)
    return tuple(dict.fromkeys(cleaned))


def _parse_server_domains(html: str) -> tuple[str, ...]:
    """Extract the mailbox domain list embedded in the 22.do inbox page."""
    match = _SERVER_DOMAINS_RE.search(html)
    if match is None:
        raise APIError("22.do inbox page does not contain a domain list", payload=html[:500])
    try:
        raw = json.loads(match.group(1))
    except ValueError as exc:
        raise APIError("22.do returned a malformed domain list", payload=match.group(1)) from exc
    domains = _clean_domains(raw) if isinstance(raw, list) else ()
    if not domains:
        raise APIError("22.do returned an empty domain list", payload=match.group(1))
    return domains


def _maybe_json(value: str) -> Any:
    try:
        return json.loads(value)
    except Exception:
        return value


def _html_to_text(html: str) -> str:
    """Best-effort HTML to plain text conversion (no external dependencies)."""
    text = re.sub(r"(?is)<(script|style|noscript).*?>.*?(</\1>)", " ", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(
        r"(?i)</(p|div|tr|li|ul|ol|table|h[1-6]|section|article|header|footer)>",
        "\n",
        text,
    )
    text = re.sub(r"(?i)<li\b[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    replacements = {
        "&nbsp;": " ",
        "&amp;": "&",
        "&lt;": "<",
        "&gt;": ">",
        "&quot;": '"',
        "&#39;": "'",
        "&#039;": "'",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    # collapse excessive blank lines
    out: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if not blank:
                out.append("")
            blank = True
            continue
        blank = False
        out.append(line)
    return "\n".join(out).strip()


class _MessageFrameParser(HTMLParser):
    """Find the first 22.do message frame in a content page."""

    def __init__(self, page_url: str, base_url: str) -> None:
        super().__init__()
        self.page_url = page_url
        self.origin = urlsplit(base_url)[:2]
        self.view_url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.view_url is not None or tag != "iframe":
            return
        src = dict(attrs).get("src")
        if not src:
            return
        try:
            url = urlsplit(urljoin(self.page_url, src))
        except ValueError:
            return
        if url[:2] == self.origin and re.fullmatch(r"/view/[^/]+", url.path):
            self.view_url = url._replace(fragment="").geturl()


class Mail22Client:
    """Client for 22.do temporary mailboxes.

    Args:
        base_url: 22.do base URL.
        timeout: Default request timeout (seconds).
        session: Optional :class:`requests.Session` to reuse.
        proxy: Optional HTTP, HTTPS, SOCKS5, or SOCKS5H proxy URL for requests.
        user_agent: User-Agent header value.
        uuid: Stable device identifier used by 22.do token issuance.
            If omitted, a random 32-character hex value is generated.
        domains: Mailbox domains used for random addresses. If omitted, the
            current list is fetched from 22.do on first use and cached.

    Example:
        >>> from mail22 import Mail22Client
        >>> client = Mail22Client()
        >>> mailbox = client.create_mailbox()
        >>> mailbox.email
        'k3j9x0q2m8w1z7ab@linshiyou.com'
    """

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 20.0,
        session: requests.Session | None = None,
        proxy: str | None = None,
        user_agent: str = _DEFAULT_USER_AGENT,
        uuid: str | None = None,
        domains: Iterable[str] | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = float(timeout)
        self.session = session or requests.Session()
        self._owns_session = session is None
        self._proxies = {"http": proxy, "https": proxy} if proxy is not None else {}
        self.uuid = uuid or secrets.token_hex(16)
        self._domains: tuple[str, ...] | None = None
        if domains is not None:
            self.domains = domains
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "application/json, text/plain, */*",
                "Origin": self.base_url,
                "Referer": self.base_url + "/inbox",
            }
        )

    @property
    def domains(self) -> tuple[str, ...]:
        """Mailbox domains for random addresses, fetched from 22.do on first access."""
        if self._domains is None:
            self._domains = self.fetch_domains()
        return self._domains

    @domains.setter
    def domains(self, domains: Iterable[str]) -> None:
        if isinstance(domains, str):
            raise TypeError("domains must be an iterable of domain names, not a string")
        cleaned = _clean_domains(domains)
        if not cleaned:
            raise ValueError("domains must contain at least one valid domain")
        self._domains = cleaned

    def __enter__(self) -> Mail22Client:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP session if owned by this client."""
        if self._owns_session:
            self.session.close()

    # ------------------------------------------------------------------
    # Internal HTTP helpers
    # ------------------------------------------------------------------

    def _url(self, path: str) -> str:
        if path.startswith(("http://", "https://")):
            return path
        return self.base_url + (path if path.startswith("/") else "/" + path)

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        token: str | None = None,
        timeout: float | None = None,
        stream: bool = False,
        referer: str | None = None,
        accept: str | None = None,
    ) -> requests.Response:
        headers: dict[str, str] = {}
        if accept is not None:
            headers["Accept"] = accept
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if referer is not None:
            headers["Referer"] = self._url(referer)
        return self.session.request(
            method,
            self._url(path),
            json=dict(json_body) if json_body is not None else None,
            params=dict(params) if params is not None else None,
            headers=headers,
            timeout=self.timeout if timeout is None else timeout,
            stream=stream,
            proxies=self._proxies.copy(),
        )

    def _parse_json_response(self, response: requests.Response) -> Any:
        content_type = response.headers.get("content-type", "")
        if "application/json" not in content_type:
            text = response.text[:500]
            if response.status_code == 404:
                raise NotFoundError("Resource not found", status_code=404, payload=text)
            raise APIError(
                f"Unexpected response (HTTP {response.status_code}, content-type={content_type!r})",
                status_code=response.status_code,
                payload=text,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise APIError(
                f"Invalid JSON response (HTTP {response.status_code})",
                status_code=response.status_code,
                payload=response.text[:500],
            ) from exc

        if isinstance(data, dict):
            status = data.get("status")
            code = data.get("code")
            has_error = status is False or (isinstance(code, int) and code >= 400)
            if has_error:
                message = str(
                    data.get("msg") or data.get("message") or data.get("error") or "Request failed"
                )
                status_code = code if isinstance(code, int) else response.status_code
                if status_code == 404:
                    raise NotFoundError(message, status_code=status_code, payload=data)
                raise APIError(message, status_code=status_code, payload=data)

        if response.status_code >= 400:
            raise APIError(
                f"HTTP {response.status_code}",
                status_code=response.status_code,
                payload=data,
            )
        return data

    def _post_json(
        self,
        path: str,
        payload: Mapping[str, Any],
        *,
        token: str | None = None,
        deadline: float | None = None,
        referer: str | None = None,
    ) -> dict[str, Any]:
        request_timeout = None
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WaitTimeoutError("Timed out waiting for a matching message")
            if remaining <= self.timeout:
                request_timeout = remaining
        try:
            response = self._request(
                "POST",
                path,
                json_body=payload,
                token=token,
                timeout=request_timeout,
                referer=referer,
            )
        except requests.exceptions.Timeout as exc:
            if request_timeout is not None:
                raise WaitTimeoutError("Timed out waiting for a matching message") from exc
            raise
        if deadline is not None and time.monotonic() >= deadline:
            raise WaitTimeoutError("Timed out waiting for a matching message")
        data = self._parse_json_response(response)
        if not isinstance(data, dict):
            raise APIError(
                "Expected JSON object response",
                status_code=response.status_code,
                payload=data,
            )
        return data

    # ------------------------------------------------------------------
    # Mailbox operations
    # ------------------------------------------------------------------

    def fetch_domains(self) -> tuple[str, ...]:
        """Fetch the current mailbox domains from 22.do.

        The result is not cached; use :attr:`domains` or :meth:`refresh_domains`
        for the cached list.

        Raises:
            APIError: If the inbox page cannot be loaded or has no domain list.
        """
        response = self._request("GET", "/inbox", accept="text/html,*/*")
        if response.status_code >= 400:
            raise APIError(
                f"Failed to load the 22.do domain list (HTTP {response.status_code})",
                status_code=response.status_code,
                payload=response.text[:500],
            )
        return _parse_server_domains(response.text)

    def refresh_domains(self) -> tuple[str, ...]:
        """Fetch the current mailbox domains from 22.do and update :attr:`domains`."""
        self._domains = self.fetch_domains()
        return self._domains

    def list_domains(self, *, provider: Provider | None = None) -> tuple[str, ...]:
        """List mailbox domains, optionally for one provider.

        ``"22do"`` domains come from :attr:`domains`; Gmail and Microsoft
        domains are fixed by those providers.
        """
        if provider is None:
            return tuple(dict.fromkeys((*self.domains, *_GMAIL_DOMAINS, *_MICROSOFT_DOMAINS)))
        if provider == "22do":
            return self.domains
        if provider not in _PROVIDER_DOMAINS:
            raise ValueError(f"Unknown provider: {provider!r}")
        return _PROVIDER_DOMAINS[provider]

    def random_domain(self, *, provider: Provider = "22do") -> str:
        """Pick a domain from the configured pool or a supported provider."""
        return secrets.choice(self.list_domains(provider=provider))

    def random_email(self, *, domain: str | None = None, local_part: str | None = None) -> str:
        """Generate a random mailbox address.

        Args:
            domain: Mailbox domain. Defaults to a random one from :attr:`domains`.
            local_part: Local part to use. Defaults to a random value.
        """
        selected_domain = domain or self.random_domain()
        if selected_domain.strip().lower().removeprefix("@") in (
            *_GMAIL_DOMAINS,
            *_MICROSOFT_DOMAINS,
        ):
            raise ValueError("Use create_mailbox() to get a Gmail or Microsoft alias from 22.do")
        selected_local = local_part or _random_local_part()
        return f"{selected_local}@{selected_domain}"

    def normalize_email(self, email: str) -> str:
        """Normalize an address for token lookups.

        Ordinary 22.do domains drop the local part's plus tag; guest Gmail and
        Microsoft addresses keep it.
        """
        return _normalize_email(email)

    def apply_token(self, email: str) -> dict[str, Any]:
        """Request a mailbox token for ``email``.

        Returns the raw API response. Most users should use
        :meth:`create_mailbox` or :meth:`ensure_token` instead.
        """
        return self._apply_token(email)

    def _apply_token(self, email: str, *, deadline: float | None = None) -> dict[str, Any]:
        payload = {"email": email, "uuid": self.uuid}
        try:
            data = self._post_json("/action/mailbox/applyToken", payload, deadline=deadline)
        except APIError as exc:
            raise AuthenticationError(
                f"Failed to obtain mailbox token for {email!r}: {exc}"
            ) from exc
        token_data = data.get("data")
        if not isinstance(token_data, dict) or not token_data.get("token"):
            raise AuthenticationError(f"Failed to obtain mailbox token for {email!r}")
        return data

    def ensure_token(self, mailbox: Mailbox) -> Mailbox:
        """Ensure ``mailbox`` has a valid token, refreshing it if needed."""
        return self._ensure_token(mailbox)

    def _ensure_token(self, mailbox: Mailbox, *, deadline: float | None = None) -> Mailbox:
        if mailbox.token_is_valid():
            return mailbox
        if deadline is None:
            data = self.apply_token(mailbox.email)
        else:
            data = self._apply_token(mailbox.email, deadline=deadline)
        token_data = data.get("data")
        assert isinstance(token_data, dict)  # for type checkers; validated above
        mailbox.token = str(token_data["token"])
        exp = token_data.get("expireTime")
        mailbox.token_expires_at = int(exp) if isinstance(exp, (int, float)) else None
        return mailbox

    def get_account(self, email: str) -> Mailbox:
        """Resolve mailbox information for an address.

        This does not require a mailbox token.
        """
        data = self._post_json("/action/mailbox/account", {"email": email})
        account = data.get("data")
        if not isinstance(account, dict) or not account.get("email"):
            raise APIError("Mailbox account response is missing data.email", payload=data)
        return Mailbox.from_account_payload(account)

    def create_mailbox(
        self,
        email: str | None = None,
        *,
        domain: str | None = None,
        provider: Provider | None = None,
    ) -> Mailbox:
        """Create/attach a mailbox and return an authenticated :class:`Mailbox`.

        22.do mailboxes are lightweight: an address can be used as soon as it is
        requested. This method uses the site's generator or opens a specified
        address and obtains a token for its inbox.

        Args:
            email: Full email address to use. If omitted, a random address is generated.
            domain: Domain used when generating a random address.
            provider: Optional provider. Gmail defaults to gmail.com; Microsoft
                picks outlook.com or hotmail.com. Omit to use ordinary 22.do domains.
        """
        if email:
            address = self.normalize_email(email)
            self._check_provider_domain(provider, address.rsplit("@", 1)[1])
        else:
            if domain is None:
                domain = (
                    "gmail.com"
                    if provider == "gmail"
                    else self.random_domain(provider=provider or "22do")
                )
            domain = domain.strip().lower().removeprefix("@")
            if not domain or "@" in domain or any(c.isspace() for c in domain):
                raise ValueError(f"Invalid mailbox domain: {domain!r}")
            self._check_provider_domain(provider, domain)
            if domain in (*_GMAIL_DOMAINS, *_MICROSOFT_DOMAINS):
                address = self._generate_alias(domain)
            else:
                address = self.random_email(domain=domain)
        mailbox = self.get_account(address)
        self.ensure_token(mailbox)
        return mailbox

    def _check_provider_domain(self, provider: Provider | None, domain: str) -> None:
        if provider is not None and domain not in self.list_domains(provider=provider):
            raise ValueError(f"Domain {domain!r} is not available for {provider!r}")

    def _generate_alias(self, domain: str) -> str:
        gmail = domain in _GMAIL_DOMAINS
        action = "gmail" if gmail else "microsoft"
        provider_domains = _GMAIL_DOMAINS if gmail else _MICROSOFT_DOMAINS
        page = "/fake-gmail-generator" if gmail else f"/temporary-{domain.split('.')[0]}"
        path = f"/action/mailbox/{action}"
        for _ in range(_ALIAS_GENERATION_ATTEMPTS):
            response = self._post_json(path, {"domain": domain}, referer=page)
            data = response.get("data")
            address = data.get("email") if isinstance(data, dict) else None
            if not isinstance(address, str):
                raise APIError("Mailbox generator response is missing data.email", payload=response)
            try:
                generated = self.normalize_email(address)
            except ValueError as exc:
                raise APIError(
                    "Mailbox generator returned an invalid address", payload=response
                ) from exc
            generated_domain = generated.rsplit("@", 1)[1]
            if generated_domain == domain:
                return generated
            if generated_domain not in provider_domains:
                raise APIError("Mailbox generator returned a different domain", payload=response)
        raise APIError(
            f"22.do did not return an address on {domain} "
            f"after {_ALIAS_GENERATION_ATTEMPTS} attempts"
        )

    def create_mailboxes(
        self,
        count: int,
        *,
        domain: str | None = None,
        provider: Provider | None = None,
    ) -> list[Mailbox]:
        """Create several random mailboxes using the same client session.

        Requests run in sequence and stop on the first error. Any mailboxes
        already created remain available until they expire.
        """
        _validate_mailbox_count(count)
        if provider is None:
            return [self.create_mailbox(domain=domain) for _ in range(count)]
        return [self.create_mailbox(domain=domain, provider=provider) for _ in range(count)]

    def change_mailbox(self, mailbox: Mailbox) -> Mailbox:
        """Ask 22.do for a new random mailbox and return it.

        The original ``mailbox`` object is not mutated.
        """
        data = self._post_json("/action/mailbox/change", {"email": mailbox.email})
        account = data.get("data")
        if not isinstance(account, dict) or not account.get("email"):
            raise APIError("Mailbox change response is missing data.email", payload=data)
        new_mailbox = Mailbox.from_account_payload(account)
        self.ensure_token(new_mailbox)
        return new_mailbox

    def delay_mailbox(self, mailbox: Mailbox) -> int:
        """Extend the mailbox lifetime.

        Returns:
            Remaining mailbox lifetime in seconds.
        """
        data = self._post_json("/action/mailbox/delay", {"email": mailbox.email})
        payload = data.get("data")
        time_left = payload.get("timeLeft") if isinstance(payload, dict) else None
        if not isinstance(time_left, (int, float)):
            raise APIError("Mailbox delay response is missing data.timeLeft", payload=data)
        mailbox.time_left = int(time_left)
        return mailbox.time_left

    def delete_mailbox(self, mailbox: Mailbox, *, language: str = "en-US") -> dict[str, Any]:
        """Delete a mailbox."""
        return self._post_json(
            "/action/mailbox/delete",
            {"email": mailbox.email, "language": language},
        )

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------

    def list_messages(
        self,
        mailbox: Mailbox,
        *,
        since: int = 0,
        ensure_auth: bool = True,
    ) -> list[MessageSummary]:
        """List inbox messages.

        Args:
            mailbox: Target mailbox.
            since: Unix timestamp; only messages newer than this value are returned.
            ensure_auth: Refresh token automatically when needed.
        """
        return self._list_messages(mailbox, since=since, ensure_auth=ensure_auth)

    def _list_messages(
        self,
        mailbox: Mailbox,
        *,
        since: int,
        ensure_auth: bool = True,
        deadline: float | None = None,
    ) -> list[MessageSummary]:
        if ensure_auth:
            if deadline is None:
                self.ensure_token(mailbox)
            else:
                self._ensure_token(mailbox, deadline=deadline)
        if not mailbox.token:
            raise AuthenticationError("Mailbox token is missing")

        data = self._post_json(
            "/action/mailbox/message",
            {"email": mailbox.email, "lastime": int(since)},
            token=mailbox.token,
            deadline=deadline,
        )
        items = data.get("data")
        if items is None:
            items = []
        if not isinstance(items, list):
            raise APIError("Unexpected message list payload", payload=data)

        messages: list[MessageSummary] = []
        for item in items:
            if isinstance(item, dict):
                summary = MessageSummary.from_payload(item)
                if summary.message_id:
                    messages.append(summary)
        return messages

    def get_message(
        self,
        message_or_id: MessageSummary | Message | str,
        *,
        mailbox: Mailbox | None = None,
    ) -> Message:
        """Get a :class:`Message` from an ID/summary.

        When ``message_or_id`` is a string, ``mailbox`` is required and the
        inbox is searched for the matching message.
        """
        if isinstance(message_or_id, Message):
            return message_or_id
        if isinstance(message_or_id, MessageSummary):
            return Message(summary=message_or_id)
        if not isinstance(message_or_id, str) or not message_or_id.strip():
            raise TypeError("message_or_id must be a Message, MessageSummary, or non-empty string")
        if mailbox is None:
            raise ValueError("mailbox is required when resolving a message by id")

        needle = message_or_id.strip()
        for summary in self.list_messages(mailbox):
            if summary.message_id == needle:
                return Message(summary=summary)
        raise NotFoundError(f"Message not found: {needle}", status_code=404)

    def fetch_message_content(self, message: Message | MessageSummary | str) -> Message:
        """Fetch message HTML content from 22.do's public content page.

        The 22.do inbox list endpoint returns metadata. This method attempts to
        fetch ``/content/{messageId}`` and load its same-origin ``/view/``
        iframe when present. ``content_url`` identifies the page serving the
        body, which is returned as HTML and best-effort plain text.

        Note:
            An HTTP 404 from the content page or its iframe raises
            :class:`NotFoundError`.
        """
        msg = self._coerce_message(message)
        url = self._url(f"/content/{msg.message_id}")
        response = self._fetch_content_page(url, msg.message_id)
        html = response.text
        parser = _MessageFrameParser(response.url, self.base_url)
        parser.feed(html)
        parser.close()
        if parser.view_url is not None:
            url = parser.view_url
            html = self._fetch_content_page(url, msg.message_id, referer=response.url).text

        msg.content_url = url
        msg.content_html = html
        msg.content_text = _html_to_text(html)
        return msg

    def _fetch_content_page(
        self, url: str, message_id: str, *, referer: str | None = None
    ) -> requests.Response:
        headers = {"Accept": "text/html,*/*"}
        if referer is not None:
            headers["Referer"] = referer
        # Keep frame requests at the validated URL, including when it redirects.
        response = self.session.get(
            url,
            timeout=self.timeout,
            headers=headers,
            allow_redirects=referer is None,
            proxies=self._proxies.copy(),
        )
        if response.status_code == 404:
            raise NotFoundError(
                f"Message content not found: {message_id}",
                status_code=404,
                payload=url,
            )
        if response.status_code >= 400 or (referer is not None and response.is_redirect):
            raise APIError(
                f"Failed to fetch message content (HTTP {response.status_code})",
                status_code=response.status_code,
                payload=url,
            )
        return response

    def delete_message(
        self,
        mailbox: Mailbox,
        message_or_id: MessageSummary | Message | str,
    ) -> dict[str, Any]:
        """Delete a message from the mailbox."""
        self.ensure_token(mailbox)
        if not mailbox.token:
            raise AuthenticationError("Mailbox token is missing")
        message_id = self._message_id(message_or_id)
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
        predicate: Callable[[MessageSummary], bool] | None = None,
    ) -> MessageSummary:
        """Poll the inbox until a matching message arrives.

        Args:
            mailbox: Target mailbox.
            timeout: Wait budget in seconds. Zero checks the inbox once.
                Requests already in progress remain subject to socket timeouts.
            interval: Poll interval in seconds.
            since: Only consider messages newer than this Unix timestamp.
            predicate: Optional filter; the first matching message is returned.

        Raises:
            mail22.errors.TimeoutError: If no matching message arrives in time.
        """
        if not timeout >= 0:
            raise ValueError("timeout must be >= 0")
        if not interval > 0:
            raise ValueError("interval must be > 0")

        deadline = time.monotonic() + timeout if timeout else None
        seen: set[str] = set()
        last_seen = int(since)

        while True:
            if deadline is None:
                messages = self.list_messages(mailbox, since=last_seen)
            else:
                messages = self._list_messages(mailbox, since=last_seen, deadline=deadline)
            # Newest-first from API; process oldest-first for predictable behavior.
            for message in reversed(messages):
                if deadline is not None and time.monotonic() >= deadline:
                    break
                if not message.message_id or message.message_id in seen:
                    continue
                seen.add(message.message_id)
                if message.time and message.time > last_seen:
                    last_seen = message.time
                if (predicate is None or predicate(message)) and (
                    deadline is None or time.monotonic() < deadline
                ):
                    return message

            remaining = deadline - time.monotonic() if deadline is not None else 0.0
            if remaining <= 0:
                raise WaitTimeoutError("Timed out waiting for a matching message")
            time.sleep(min(interval, remaining))

    def stream_events(
        self,
        mailbox: Mailbox,
        *,
        ensure_auth: bool = True,
    ) -> Iterator[dict[str, Any]]:
        """Yield server-sent events from 22.do's mailbox stream.

        This is a low-level generator. The server may close the connection
        periodically; callers can reconnect as needed.

        Yields:
            Dictionaries with ``event`` and ``data`` keys.
        """
        if ensure_auth:
            self.ensure_token(mailbox)
        if not mailbox.token:
            raise AuthenticationError("Mailbox token is missing")

        response = self._request(
            "GET",
            "/action/mailbox/stream",
            params={"email": mailbox.email, "token": mailbox.token},
            stream=True,
            timeout=None,
        )
        if response.status_code >= 400:
            payload = response.text[:500]
            response.close()
            raise APIError(
                f"Stream request failed (HTTP {response.status_code})",
                status_code=response.status_code,
                payload=payload,
            )

        event_name = "message"
        data_lines: list[str] = []
        try:
            for raw_line in response.iter_lines(decode_unicode=True):
                if raw_line is None:
                    continue
                line = raw_line.rstrip("\r")
                if line == "":
                    if data_lines:
                        yield {"event": event_name, "data": _maybe_json("\n".join(data_lines))}
                    event_name = "message"
                    data_lines = []
                    continue
                if line.startswith(":"):
                    continue
                if line.startswith("event:"):
                    event_name = line[len("event:") :].strip() or "message"
                    continue
                if line.startswith("data:"):
                    data_lines.append(line[len("data:") :].lstrip())
            if data_lines:
                yield {"event": event_name, "data": _maybe_json("\n".join(data_lines))}
        finally:
            response.close()

    # ------------------------------------------------------------------
    # Utilities
    # ------------------------------------------------------------------

    @staticmethod
    def _message_id(message_or_id: MessageSummary | Message | str) -> str:
        if isinstance(message_or_id, Message):
            return message_or_id.message_id
        if isinstance(message_or_id, MessageSummary):
            return message_or_id.message_id
        if isinstance(message_or_id, str) and message_or_id.strip():
            return message_or_id.strip()
        raise TypeError("message_or_id must be a Message, MessageSummary, or non-empty string")

    @staticmethod
    def _coerce_message(message: Message | MessageSummary | str) -> Message:
        if isinstance(message, Message):
            return message
        if isinstance(message, MessageSummary):
            return Message(summary=message)
        if isinstance(message, str) and message.strip():
            return Message(summary=MessageSummary(message_id=message.strip()))
        raise TypeError("message must be a Message, MessageSummary, or non-empty string id")


__all__ = ["Mail22Client", "DEFAULT_BASE_URL"]
