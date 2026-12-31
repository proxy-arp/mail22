from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
import responses
from responses import matchers

import mail22.client as client_module
from mail22 import APIError, AuthenticationError, Mail22Client, Mailbox, NotFoundError
from mail22.errors import TimeoutError as WaitTimeoutError

BASE = "https://22.do"


def add_apply_token(email: str = "test@linshiyou.com", token: str = "tok") -> None:
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/applyToken",
        json={"status": True, "msg": "success", "data": {"token": token, "expireTime": 4102444800}},
        status=200,
    )


def add_account(email: str = "test@linshiyou.com") -> None:
    local, domain = email.split("@", 1)
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/account",
        json={
            "status": True,
            "msg": "success",
            "data": {
                "email": email,
                "account": local,
                "domain": domain,
                "type": "domain",
                "timeLeft": 86400,
            },
        },
        status=200,
    )


def add_generator(email: str, *, action: str, domain: str | None = None) -> None:
    domain = domain or email.rsplit("@", 1)[1]
    page = "fake-gmail-generator" if action == "gmail" else f"temporary-{domain.split('.')[0]}"
    responses.post(
        f"{BASE}/action/mailbox/{action}",
        json={"status": True, "data": {"email": email}},
        match=[
            matchers.json_params_matcher({"domain": domain}),
            matchers.header_matcher({"Referer": f"{BASE}/{page}"}),
        ],
    )


@pytest.mark.parametrize("scheme", ["socks5", "socks5h", "http"])
@responses.activate
def test_explicit_proxy_routes_api_and_content_requests(
    scheme: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("https_proxy", "http://environment.example:8080")
    monkeypatch.setenv("no_proxy", "")
    proxy = f"{scheme}://127.0.0.1:1080"
    add_account()
    responses.get(f"{BASE}/content/abc", body='<iframe src="/view/body-token"></iframe>')
    responses.get(f"{BASE}/view/body-token", body="<p>Body</p>")

    with requests.Session() as session, Mail22Client(session=session, proxy=proxy) as client:
        send = Mock(wraps=session.send)
        monkeypatch.setattr(session, "send", send)
        client.get_account("test@linshiyou.com")
        assert client.fetch_message_content("abc").content_text == "Body"

        assert session.proxies == {}
        assert [call.kwargs["proxies"]["https"] for call in send.call_args_list] == [proxy] * 3


@responses.activate
def test_create_mailbox_random() -> None:
    add_account("abc@linshiyou.com")
    add_apply_token("abc@linshiyou.com", token="jwt-token")

    client = Mail22Client(domains=["linshiyou.com"], uuid="u" * 32)
    client.random_email = Mock(return_value="abc@linshiyou.com")  # type: ignore[method-assign]
    mailbox = client.create_mailbox()

    assert mailbox.email == "abc@linshiyou.com"
    assert mailbox.domain == "linshiyou.com"
    assert mailbox.token == "jwt-token"
    assert mailbox.token_is_valid()


def test_random_email_uses_configured_domain() -> None:
    with Mail22Client(domains=["one.example"]) as client:
        assert client.random_domain() == "one.example"
        assert client.random_email().endswith("@one.example")
        assert client.random_email(domain="two.example", local_part="hello") == "hello@two.example"
        assert client.list_domains(provider="gmail") == ("gmail.com", "googlemail.com")
        assert client.list_domains(provider="microsoft") == ("outlook.com", "hotmail.com")
        assert client.list_domains(provider="22do") == ("one.example",)
        with pytest.raises(ValueError, match="create_mailbox"):
            client.random_email(domain="gmail.com")


INBOX_PAGE = """
<select class="form-select select-domains" name="customDomain"></select>
<script>
const serverDomains = ["linshiyou.com","Colabeta.com","fft.edu.do","bad domain","linshiyou.com"];
    const reserved = ["admin","root"];
</script>
"""


@responses.activate
def test_domains_are_fetched_from_inbox_page_once() -> None:
    page = responses.get(f"{BASE}/inbox", body=INBOX_PAGE)

    with Mail22Client() as client:
        assert client.domains == ("linshiyou.com", "colabeta.com", "fft.edu.do")
        assert client.random_domain() in client.domains
        assert client.list_domains(provider="22do") == client.domains

    assert page.call_count == 1
    assert responses.calls[0].request.headers["Accept"] == "text/html,*/*"


@responses.activate
def test_create_mailbox_uses_fetched_domains() -> None:
    responses.get(f"{BASE}/inbox", body='<script>const serverDomains = ["only.example"];</script>')
    add_account("abc@only.example")
    add_apply_token("abc@only.example")

    with Mail22Client() as client:
        mailbox = client.create_mailbox()

    assert mailbox.email == "abc@only.example"
    account_request = responses.calls[1].request
    assert account_request.body is not None
    assert b"@only.example" in account_request.body


@responses.activate
def test_refresh_domains_replaces_cached_list() -> None:
    responses.get(f"{BASE}/inbox", body='<script>const serverDomains = ["new.example"];</script>')

    with Mail22Client(domains=["old.example"]) as client:
        assert client.domains == ("old.example",)
        assert client.refresh_domains() == ("new.example",)
        assert client.domains == ("new.example",)


@pytest.mark.parametrize(
    ("body", "status", "message"),
    [
        ("<html></html>", 200, "does not contain a domain list"),
        ("<script>const serverDomains = [];</script>", 200, "empty domain list"),
        ("<script>const serverDomains = [1, 'a'];</script>", 200, "malformed domain list"),
        ("Bad gateway", 502, "HTTP 502"),
    ],
)
@responses.activate
def test_fetch_domains_errors(body: str, status: int, message: str) -> None:
    responses.get(f"{BASE}/inbox", body=body, status=status)

    with Mail22Client() as client, pytest.raises(APIError, match=message):
        client.fetch_domains()


@pytest.mark.parametrize(
    ("domains", "error"), [([], ValueError), (["bad domain"], ValueError), ("a.example", TypeError)]
)
def test_configured_domains_are_validated(domains: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        Mail22Client(domains=domains)  # type: ignore[arg-type]


@responses.activate
def test_create_mailboxes_on_one_domain() -> None:
    addresses = ["first@linshiyou.com", "second@linshiyou.com"]
    for address in addresses:
        add_account(address)
        add_apply_token(address, token=f"token-for-{address}")

    with Mail22Client() as client:
        generate = Mock(side_effect=addresses)
        client.random_email = generate  # type: ignore[method-assign]
        mailboxes = client.create_mailboxes(2, domain="linshiyou.com")

    assert [mailbox.email for mailbox in mailboxes] == addresses
    assert [mailbox.token for mailbox in mailboxes] == [
        f"token-for-{address}" for address in addresses
    ]
    assert [call.kwargs for call in generate.call_args_list] == [
        {"domain": "linshiyou.com"},
        {"domain": "linshiyou.com"},
    ]
    assert len(responses.calls) == 4


@pytest.mark.parametrize(
    ("domain", "action"),
    [
        ("gmail.com", "gmail"),
        ("googlemail.com", "gmail"),
        ("outlook.com", "microsoft"),
        ("hotmail.com", "microsoft"),
    ],
)
@responses.activate
def test_create_and_read_guest_alias(domain: str, action: str) -> None:
    address = f"guest+tag@{domain}"
    if domain == "hotmail.com":
        add_generator("guest+first@outlook.com", action=action, domain=domain)
    add_generator(address, action=action)
    add_account(address)
    add_apply_token(address, token="mailbox-token")
    responses.post(
        f"{BASE}/action/mailbox/message",
        json={"status": True, "data": []},
        match=[
            matchers.json_params_matcher({"email": address, "lastime": 0}),
            matchers.header_matcher({"Authorization": "Bearer mailbox-token"}),
        ],
    )
    with Mail22Client() as client:
        mailbox = client.create_mailbox(domain=domain)
        assert mailbox.email == address
        assert client.list_messages(mailbox) == []
    assert "Authorization" not in responses.calls[0].request.headers


@responses.activate
def test_create_gmail_provider_uses_gmail_com() -> None:
    address = "guest+tag@gmail.com"
    add_generator("guest+first@googlemail.com", action="gmail", domain="gmail.com")
    add_generator(address, action="gmail")
    add_account(address)
    add_apply_token(address)
    with Mail22Client() as client:
        assert client.create_mailbox(provider="gmail").email == address
        with pytest.raises(ValueError, match="not available"):
            client.create_mailbox(domain="hotmail.com", provider="gmail")


@responses.activate
def test_create_mailbox_rejects_unexpected_generated_domain() -> None:
    responses.post(
        f"{BASE}/action/mailbox/gmail",
        json={"status": True, "data": {"email": "guest+tag@googlemail.com"}},
        match=[matchers.json_params_matcher({"domain": "gmail.com"})],
    )
    with Mail22Client() as client, pytest.raises(APIError, match="after 6 attempts"):
        client.create_mailbox(provider="gmail")
    assert len(responses.calls) == 6


@pytest.mark.parametrize(
    ("count", "error"), [(0, ValueError), (-1, ValueError), (True, TypeError), (2.5, TypeError)]
)
@responses.activate
def test_create_mailboxes_rejects_invalid_count(count: int, error: type[Exception]) -> None:
    with Mail22Client() as client, pytest.raises(error):
        client.create_mailboxes(count)

    assert not responses.calls


@responses.activate
def test_list_messages() -> None:
    add_account()
    add_apply_token()
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/message",
        json={
            "status": True,
            "data": [
                {
                    "time": 1798537800,
                    "subject": "Hello",
                    "from": "alice@example.com",
                    "to": "test@linshiyou.com",
                    "messageId": "msg1",
                    "expireTime": 1798624200,
                }
            ],
        },
        status=200,
    )

    client = Mail22Client(uuid="u" * 32)
    mailbox = client.create_mailbox("test@linshiyou.com")
    messages = client.list_messages(mailbox)

    assert len(messages) == 1
    msg = messages[0]
    assert msg.message_id == "msg1"
    assert msg.subject == "Hello"
    assert msg.from_address == "alice@example.com"
    assert msg.received_at is not None


@responses.activate
def test_delete_message_uses_auth() -> None:
    add_account()
    add_apply_token(token="secret")
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/deleteMessage",
        json={"status": True, "msg": "success"},
        status=200,
    )

    client = Mail22Client(uuid="u" * 32)
    mailbox = client.create_mailbox("test@linshiyou.com")
    result = client.delete_message(mailbox, "msg1")

    assert result["status"] is True
    sent = responses.calls[-1].request
    assert sent.headers["Authorization"] == "Bearer secret"


@responses.activate
def test_wait_for_message_timeout() -> None:
    add_account()
    add_apply_token()
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/message",
        json={"status": True, "data": []},
        status=200,
    )

    client = Mail22Client(uuid="u" * 32)
    mailbox = client.create_mailbox("test@linshiyou.com")

    with pytest.raises(WaitTimeoutError):
        client.wait_for_message(mailbox, timeout=0, interval=0.01)
    assert responses.calls[-1].request.url == f"{BASE}/action/mailbox/message"
    assert len(responses.calls) == 3


@responses.activate
def test_wait_for_message_stops_polling_at_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0.0

    def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    inbox = responses.post(f"{BASE}/action/mailbox/message", json={"status": True, "data": []})
    mailbox = Mailbox("test@linshiyou.com", token="tok", token_expires_at=4102444800)

    with Mail22Client() as client, pytest.raises(WaitTimeoutError):
        client.wait_for_message(mailbox, timeout=0.5, interval=5)

    assert now == 0.5
    assert inbox.call_count == 1


@responses.activate
def test_wait_shares_timeout_with_token_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0.0

    def issue_token(request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        nonlocal now
        now += 0.25
        return (
            200,
            {"Content-Type": "application/json"},
            '{"status": true, "data": {"token": "tok", "expireTime": 4102444800}}',
        )

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: now))
    responses.add_callback(responses.POST, f"{BASE}/action/mailbox/applyToken", issue_token)
    responses.post(f"{BASE}/action/mailbox/message", body=requests.exceptions.ReadTimeout())
    mailbox = Mailbox("test@linshiyou.com")

    with Mail22Client() as client:
        send = Mock(wraps=client.session.send)
        monkeypatch.setattr(client.session, "send", send)
        with pytest.raises(WaitTimeoutError) as exc:
            client.wait_for_message(mailbox, timeout=0.5)

    assert isinstance(exc.value.__cause__, requests.exceptions.ReadTimeout)
    assert [call.kwargs["timeout"] for call in send.call_args_list] == [0.5, 0.25]


@responses.activate
def test_wait_for_message_with_predicate() -> None:
    add_account()
    add_apply_token()
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/message",
        json={"status": True, "data": []},
        status=200,
    )
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/message",
        json={
            "status": True,
            "data": [
                {"messageId": "a", "subject": "newsletter", "from": "n@example.com", "time": 1},
                {"messageId": "b", "subject": "Your code", "from": "svc@example.com", "time": 2},
            ],
        },
        status=200,
    )

    client = Mail22Client(uuid="u" * 32)
    mailbox = client.create_mailbox("test@linshiyou.com")
    msg = client.wait_for_message(
        mailbox,
        timeout=1,
        interval=0.01,
        predicate=lambda m: "code" in m.subject.lower(),
    )

    assert msg.message_id == "b"


@responses.activate
def test_apply_token_failure() -> None:
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/applyToken",
        json={"status": False, "msg": "Invalid uuid"},
        status=200,
    )

    client = Mail22Client(uuid="bad")
    with pytest.raises(AuthenticationError):
        client.apply_token("test@linshiyou.com")


@responses.activate
def test_not_found_error() -> None:
    responses.add(
        responses.POST,
        f"{BASE}/action/mailbox/account",
        json={"code": 404, "msg": "Not found"},
        status=200,
    )
    client = Mail22Client()
    with pytest.raises(NotFoundError):
        client.get_account("missing@linshiyou.com")


@responses.activate
def test_fetch_message_content_loads_view_iframe() -> None:
    page_url = f"{BASE}/content/abc"
    view_url = f"{BASE}/view/body-token?x=1&y=2"
    body = "<p>Your code is <strong>123456</strong></p>"
    responses.get(
        page_url,
        body=(
            "<h1>Message preview</h1>"
            '<iframe src="https://example.com/view/unrelated"></iframe>'
            "<IFRAME sandbox SRC='../view/body-token?x=1&amp;y=2'></IFRAME>"
        ),
        content_type="text/html",
    )
    responses.get(
        view_url,
        body=body,
        content_type="text/html",
        match=[matchers.header_matcher({"Referer": page_url})],
    )

    with Mail22Client() as client:
        message = client.fetch_message_content("abc")

    assert message.content_url == view_url
    assert message.content_html == body
    assert message.content_text == "Your code is 123456"


@responses.activate
def test_fetch_message_content_keeps_inline_body() -> None:
    url = f"{BASE}/content/abc"
    body = '<p>Inline message</p><iframe src="https://example.com/view/unrelated"></iframe>'
    responses.get(url, body=body, content_type="text/html")

    with Mail22Client() as client:
        message = client.fetch_message_content("abc")

    assert message.content_url == url
    assert message.content_html == body
    assert message.content_text == "Inline message"


@responses.activate
def test_fetch_message_content_reports_missing_view() -> None:
    view_url = f"{BASE}/view/expired"
    responses.get(f"{BASE}/content/abc", body='<iframe src="/view/expired"></iframe>')
    responses.get(view_url, status=404)

    with Mail22Client() as client, pytest.raises(NotFoundError) as exc:
        client.fetch_message_content("abc")

    assert exc.value.status_code == 404
    assert exc.value.payload == view_url


@responses.activate
def test_api_error_for_non_json() -> None:
    responses.add(
        responses.GET,
        f"{BASE}/content/abc",
        body="<html>oops</html>",
        status=500,
        content_type="text/html",
    )
    client = Mail22Client()
    with pytest.raises(APIError) as exc:
        client.fetch_message_content("abc")
    assert exc.value.status_code == 500


def test_normalize_email() -> None:
    client = Mail22Client()
    assert client.normalize_email("Foo+tag@Example.COM") == "foo@example.com"
    with pytest.raises(ValueError):
        client.normalize_email("not-an-email")
