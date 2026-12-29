from __future__ import annotations

import pytest
import responses

from mail22 import APIError, AuthenticationError, Mail22Client, NotFoundError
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


@responses.activate
def test_create_mailbox_random() -> None:
    add_account("abc@linshiyou.com")
    add_apply_token("abc@linshiyou.com", token="jwt-token")

    client = Mail22Client(domains=["linshiyou.com"], uuid="u" * 32)
    client.random_email = lambda domain=None, local_part=None: "abc@linshiyou.com"  # type: ignore[method-assign]
    mailbox = client.create_mailbox()

    assert mailbox.email == "abc@linshiyou.com"
    assert mailbox.domain == "linshiyou.com"
    assert mailbox.token == "jwt-token"
    assert mailbox.token_is_valid()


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
