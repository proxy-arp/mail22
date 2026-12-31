# mail22

Made by Anatoliy · [proxy-arp.network](https://proxy-arp.network/)

A small, typed Python client for [22.do](https://22.do/) temporary mailboxes.

`Mail22Client` uses `requests` to talk to the 22.do website's guest generators
and inbox (`/action/mailbox/*`). It needs no API key or account login. 22.do
issues a temporary mailbox token for reading the inbox.

> **Unofficial project.** Not affiliated with 22.do. The underlying web endpoints may change at any time.

## Features

- Create or attach a temporary mailbox (random or specific address)
- Create several random mailboxes in one call with `create_mailboxes()`
- Pick a random domain or list supported guest domains
- Generate guest Gmail, Outlook, and Hotmail aliases
- Automatic mailbox token handling
- List inbox messages
- Poll for incoming messages with `wait_for_message()`
- Message body retrieval from `/content/{messageId}`, including bodies served in `/view/` iframes
- Delete messages / delete mailbox / extend mailbox lifetime
- Low-level SSE event stream helper
- Typed models and simple exceptions
- `requests`-only runtime dependency

## Installation

From source:

```bash
git clone https://github.com/proxy-arp/mail22.git
cd mail22
pip install -e .
```

Once published:

```bash
pip install mail22
```

## Quick start

```python
from mail22 import Mail22Client

with Mail22Client() as client:
    mailbox = client.create_mailbox()
    print("Mailbox:", mailbox.email)

    # Use mailbox.email in a signup flow, then wait for the email:
    message = client.wait_for_message(mailbox, timeout=120, interval=5)
    print("From:", message.from_address)
    print("Subject:", message.subject)

    # Best-effort: fetch the public message content page
    full = client.fetch_message_content(message)
    print(full.content_text)
```

## Usage

### Create a random mailbox

```python
from mail22 import Mail22Client

client = Mail22Client()
mailbox = client.create_mailbox()

print(mailbox.email)      # e.g. ab12cd34ef56@linshiyou.com
print(mailbox.domain)     # linshiyou.com
print(mailbox.time_left)  # seconds remaining
```

`create_mailbox()` picks both the local part and the domain. Use
`random_email()` to generate an address string without an HTTP request.
`client.domains` contains the configured pool. It defaults to the bundled
`DEFAULT_DOMAINS` and can be set when you construct the client.

```python
from mail22 import Mail22Client

with Mail22Client(domains=["linshiyou.com", "colabeta.com"]) as client:
    print(client.domains)
    print(client.random_domain())
    print(client.random_email())
    print(client.random_email(domain="linshiyou.com", local_part="demo"))
```

### List domains and choose a provider

```python
from mail22 import Mail22Client

with Mail22Client() as client:
    print(client.list_domains())
    print(client.list_domains(provider="22do"))
    print(client.list_domains(provider="gmail"))

    for provider in ("gmail", "outlook", "hotmail"):
        mailbox = client.create_mailbox(provider=provider)
        print(mailbox.email)
```

The domain list combines the configured ordinary domains and the supported guest
alias domains. For an exact domain pass `domain="gmail.com"`,
`domain="googlemail.com"`, `domain="outlook.com"`, or `domain="hotmail.com"`.
Use `provider="microsoft"` to choose randomly between Outlook and Hotmail.
The guest generators can return a different domain from the same provider.
The client tries up to six times for the requested domain and raises
`APIError` if it never appears. In particular, `provider="gmail"` requests
`@gmail.com` and only accepts that domain.

### Use a specific address

```python
mailbox = client.create_mailbox("my-test@linshiyou.com")
```

### Create several mailboxes

```python
from mail22 import Mail22Client

with Mail22Client() as client:
    mailboxes = client.create_mailboxes(3, domain="linshiyou.com")
    for mailbox in mailboxes:
        print(mailbox.email)
        for message in client.list_messages(mailbox):
            print(message.subject)
```

Omit `domain` to pick a domain from `client.domains` for each address. For a
batch of Gmail aliases, use `client.create_mailboxes(3, provider="gmail")`.
To open specific existing addresses, call `create_mailbox(address)` for each one.
Batch creation sends requests in sequence and stops at the first error.
Mailboxes created before the error remain available until they expire.

### List messages

```python
messages = client.list_messages(mailbox)
for msg in messages:
    print(msg.received_at, msg.from_address, msg.subject, msg.message_id)
```

### Wait for a message

```python
from mail22 import Mail22Client

client = Mail22Client()
mailbox = client.create_mailbox()

# Optional filter
message = client.wait_for_message(
    mailbox,
    timeout=120,
    interval=5,
    predicate=lambda m: "code" in m.subject.lower(),
)

full = client.fetch_message_content(message)
print(full.content_text)
```

`timeout=0` checks the inbox once without waiting for another poll. With a positive
timeout, requests during polling use the smaller of the client timeout and the
remaining wait time. A request already in progress can still exceed the wait
time, since Requests uses socket timeouts.

### Wait for a message from Gmail

Use `predicate` to match the sender's exact domain, including messages whose
sender field has a display name.

```python
from email.utils import parseaddr

from mail22 import Mail22Client, MessageSummary


def from_gmail(message: MessageSummary) -> bool:
    _, address = parseaddr(message.from_address)
    return address.rpartition("@")[2].lower() == "gmail.com"


with Mail22Client() as client:
    mailbox = client.create_mailbox()
    print("Send a message from Gmail to", mailbox.email)
    message = client.wait_for_message(mailbox, predicate=from_gmail)
    print(message.from_address, message.subject)
```

### Receive mail at a generated Gmail or Outlook alias

```python
from mail22 import Mail22Client

with Mail22Client() as client:
    mailbox = client.create_mailbox(provider="outlook")
    print("Send a test message to", mailbox.email)
    message = client.wait_for_message(mailbox, timeout=120, interval=5)
    print(message.subject)
    print(client.fetch_message_content(message).content_text)
```

Use `provider="gmail"` or `provider="hotmail"` for the corresponding domain.
`provider="microsoft"` can return either an Outlook or a Hotmail alias. Copy
the full address returned by 22.do, including dots and any `+tag`. The guest
generators issue temporary aliases and 22.do inbox access.
[Gmail generator](https://22.do/fake-gmail-generator) ·
[Outlook generator](https://22.do/temporary-outlook) ·
[Hotmail generator](https://22.do/temporary-hotmail)

### Manage mailbox

```python
# Extend mailbox lifetime (returns seconds left)
seconds_left = client.delay_mailbox(mailbox)

# Switch to a new random mailbox
new_mailbox = client.change_mailbox(mailbox)

# Delete a message
client.delete_message(mailbox, message.message_id)
```

### Low-level SSE stream

22.do exposes an SSE endpoint for new-mail notifications. `stream_events()` yields raw events:

```python
for event in client.stream_events(mailbox):
    print(event["event"], event["data"])
```

The server may close the connection periodically; reconnect if needed.

### Use a proxy

```python
from mail22 import Mail22Client

with Mail22Client(proxy="socks5h://127.0.0.1:1080") as client:
    mailbox = client.create_mailbox()
    print(mailbox.email)
```

With `socks5h://`, the proxy resolves destination hostnames. With `socks5://`,
the client resolves them locally. HTTP proxies use URLs such as
`http://127.0.0.1:8080`. The explicit `proxy` takes precedence over environment
proxy settings for API requests and message body downloads.

## API

### `Mail22Client`

```python
Mail22Client(
    base_url="https://22.do",
    timeout=20.0,
    session=None,
    proxy=None,
    user_agent="mail22/0.1.0 (+https://github.com/proxy-arp/mail22)",
    uuid=None,
    domains=None,
)
```

Methods:

| Method | Description |
|---|---|
| `list_domains(provider=None)` | List known guest domains |
| `random_domain(provider="22do")` | Pick a domain for a provider |
| `random_email(domain=None, local_part=None)` | Generate a random address |
| `create_mailbox(email=None, domain=None, provider=None)` | Generate or open a mailbox and obtain its token |
| `create_mailboxes(count, domain=None, provider=None)` | Create several random mailboxes |
| `get_account(email)` | Resolve mailbox metadata |
| `apply_token(email)` | Request mailbox JWT token |
| `ensure_token(mailbox)` | Refresh token when missing/expired |
| `list_messages(mailbox, since=0)` | List inbox messages |
| `wait_for_message(mailbox, timeout=120, interval=5, since=0, predicate=None)` | Poll until a matching message arrives |
| `get_message(message_or_id, mailbox=None)` | Normalize/resolve a message |
| `fetch_message_content(message_or_id)` | Fetch the message body, following its same-origin `/view/` iframe when present |
| `delete_message(mailbox, message_or_id)` | Delete a message |
| `change_mailbox(mailbox)` | Get a new random mailbox |
| `delay_mailbox(mailbox)` | Extend mailbox lifetime |
| `delete_mailbox(mailbox)` | Delete mailbox |
| `stream_events(mailbox)` | Yield raw SSE events |

### Models

#### `Mailbox`

- `email`, `account`, `domain`, `type`, `time_left`
- `token`, `token_expires_at`, `token_expiry`
- `token_is_valid()`

#### `MessageSummary`

- `message_id` (`id` alias), `subject`, `from_address`, `to`, `time`, `expire_time`
- `received_at`, `expires_at` (UTC datetimes)
- `raw` (original API payload)

#### `Message`

- `summary`
- `content_html`, `content_text`, `content_url` (populated by `fetch_message_content()`)

### Exceptions

- `Mail22Error` - base exception
- `APIError` - unexpected/error API response (`status_code`, `payload`)
- `AuthenticationError` - token could not be obtained/used
- `NotFoundError` - resource not found
- `TimeoutError` - `wait_for_message()` timed out

## How it works

`Mail22Client` uses endpoints observed from the 22.do web UI:

| Endpoint | Purpose | Auth |
|---|---|---|
| `POST /action/mailbox/gmail` | Generate a guest Gmail alias | none |
| `POST /action/mailbox/microsoft` | Generate a guest Outlook or Hotmail alias | none |
| `POST /action/mailbox/account` | Resolve mailbox info | none |
| `POST /action/mailbox/applyToken` | Issue mailbox JWT | none (`uuid` payload) |
| `POST /action/mailbox/message` | List messages | `Bearer` token |
| `POST /action/mailbox/change` | New random mailbox | none |
| `POST /action/mailbox/delay` | Extend lifetime | none |
| `POST /action/mailbox/deleteMessage` | Delete message | `Bearer` token |
| `GET /action/mailbox/stream` | New-mail SSE stream | token query param |

## Notes

- This library is unofficial and may break if 22.do changes its web endpoints.
- The inbox list endpoint provides metadata. Full content fetching depends on 22.do's public content page behavior.
- Poll responsibly; avoid tight loops.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]' build twine
python -m pytest
ruff check .
python -m build
python -m twine check --strict dist/*
```

## License

[MIT](LICENSE)
