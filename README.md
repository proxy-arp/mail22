# mail22

[![PyPI](https://img.shields.io/pypi/v/mail22.svg)](https://pypi.org/project/mail22/)
[![Python](https://img.shields.io/pypi/pyversions/mail22.svg)](https://pypi.org/project/mail22/)
[![CI](https://github.com/proxy-arp/mail22/actions/workflows/ci.yml/badge.svg)](https://github.com/proxy-arp/mail22/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A small, typed Python client for [22.do](https://22.do/) temporary mailboxes.

- No API key or account: uses the same guest endpoints as the 22.do website
- Live domain list, fetched from 22.do (no hard-coded domains)
- Random or specific addresses, plus guest Gmail, Outlook, and Hotmail aliases
- Automatic mailbox token handling
- `wait_for_message()` polling with filters, full message bodies, SSE stream
- HTTP and SOCKS5 proxy support
- Typed models, clear exceptions, one runtime dependency (`requests`)

> **Unofficial project.** Not affiliated with 22.do. The site's web endpoints
> may change without notice.

Made by Anatoliy · [proxy-arp.network](https://proxy-arp.network/)

## Installation

```bash
pip install mail22
```

Requires Python 3.10 or newer.

## Quick start

```python
from mail22 import Mail22Client

with Mail22Client() as client:
    mailbox = client.create_mailbox()
    print("Send an email to:", mailbox.email)

    message = client.wait_for_message(mailbox, timeout=120)
    print(message.from_address, "-", message.subject)

    full = client.fetch_message_content(message)
    print(full.content_text)
```

## Usage

### Mailboxes

```python
mailbox = client.create_mailbox()                        # random address
mailbox = client.create_mailbox("demo@linshiyou.com")    # specific address
mailbox = client.create_mailbox(domain="colabeta.com")   # random, on one domain
mailboxes = client.create_mailboxes(3)                   # several at once

print(mailbox.email, mailbox.domain, mailbox.time_left)

client.delay_mailbox(mailbox)              # extend lifetime, returns seconds left
new_mailbox = client.change_mailbox(mailbox)
client.delete_mailbox(mailbox)
```

`create_mailboxes()` runs requests in sequence and stops at the first error;
mailboxes created before it stay available until they expire.

### Domains

The client reads the current domain list from the 22.do inbox page the first
time it is needed and caches it for the lifetime of the client.

```python
client.domains            # ('linshiyou.com', 'colabeta.com', ...)
client.refresh_domains()  # fetch again and update the cache
client.random_domain()
client.random_email()     # address string only, no mailbox request
```

Pass `domains=` to use your own list and skip the request:

```python
Mail22Client(domains=["linshiyou.com", "colabeta.com"])
```

### Gmail, Outlook, and Hotmail aliases

```python
gmail = client.create_mailbox(provider="gmail")         # @gmail.com
outlook = client.create_mailbox(provider="outlook")     # @outlook.com
hotmail = client.create_mailbox(provider="hotmail")     # @hotmail.com
either = client.create_mailbox(provider="microsoft")    # Outlook or Hotmail
googlemail = client.create_mailbox(domain="googlemail.com")
```

Use the full address 22.do returns, including dots and any `+tag`. The
generators sometimes return a sibling domain from the same provider; the
client retries up to six times for the requested domain and raises `APIError`
if it never gets it.

### Messages

```python
for msg in client.list_messages(mailbox):
    print(msg.received_at, msg.from_address, msg.subject)

message = client.wait_for_message(
    mailbox,
    timeout=120,   # seconds; 0 checks the inbox once
    interval=5,
    predicate=lambda m: "code" in m.subject.lower(),
)

full = client.fetch_message_content(message)
print(full.content_html)
print(full.content_text)

client.delete_message(mailbox, message)
```

`wait_for_message()` raises `mail22.TimeoutError` when nothing matches in
time. Requests made while waiting share the remaining time budget.

### Proxies

```python
Mail22Client(proxy="socks5h://127.0.0.1:1080")
Mail22Client(proxy="http://127.0.0.1:8080")
```

`socks5h://` resolves hostnames on the proxy, `socks5://` resolves them
locally. An explicit `proxy` overrides proxy environment variables.

### Server-sent events

```python
for event in client.stream_events(mailbox):
    print(event["event"], event["data"])
```

The server closes the stream periodically; reconnect as needed.

### Errors

All exceptions derive from `mail22.Mail22Error`.

| Exception | Raised when |
|---|---|
| `APIError` | 22.do returns an error or unexpected response (`status_code`, `payload`) |
| `NotFoundError` | The message or resource does not exist (subclass of `APIError`) |
| `AuthenticationError` | A mailbox token cannot be obtained or is rejected |
| `TimeoutError` | `wait_for_message()` timed out (also a built-in `TimeoutError`) |

## API reference

```python
Mail22Client(
    base_url="https://22.do",
    timeout=20.0,
    session=None,       # reuse a requests.Session
    proxy=None,
    user_agent="mail22/<version> (+https://github.com/proxy-arp/mail22)",
    uuid=None,          # device id for token issuance; random by default
    domains=None,       # None = fetch from 22.do
)
```

| Method | Description |
|---|---|
| `domains` | Mailbox domains (fetched on first access, cached) |
| `fetch_domains()` / `refresh_domains()` | Fetch the domain list (`refresh_` also updates the cache) |
| `list_domains(provider=None)` | Domains for `"22do"`, `"gmail"`, `"microsoft"`, `"outlook"`, `"hotmail"`, or all |
| `random_domain(provider="22do")` | Pick a random domain |
| `random_email(domain=None, local_part=None)` | Generate an address string |
| `create_mailbox(email=None, domain=None, provider=None)` | Open a mailbox and obtain its token |
| `create_mailboxes(count, domain=None, provider=None)` | Create several random mailboxes |
| `get_account(email)` | Resolve mailbox metadata |
| `apply_token(email)` / `ensure_token(mailbox)` | Request or refresh a mailbox token |
| `list_messages(mailbox, since=0)` | List inbox messages |
| `wait_for_message(mailbox, timeout=120, interval=5, since=0, predicate=None)` | Poll until a matching message arrives |
| `get_message(message_or_id, mailbox=None)` | Resolve a message by ID or summary |
| `fetch_message_content(message_or_id)` | Fetch the message body as HTML and plain text |
| `delete_message(mailbox, message_or_id)` | Delete a message |
| `change_mailbox(mailbox)` | Switch to a new random mailbox |
| `delay_mailbox(mailbox)` | Extend the mailbox lifetime |
| `delete_mailbox(mailbox)` | Delete the mailbox |
| `stream_events(mailbox)` | Yield raw SSE events |

Models:

- `Mailbox`: `email`, `account`, `domain`, `type`, `time_left`, `token`,
  `token_expires_at`, `token_expiry`, `token_is_valid()`
- `MessageSummary`: `message_id` (alias `id`), `subject`, `from_address`, `to`,
  `time`, `expire_time`, `received_at`, `expires_at`, `raw`
- `Message`: `summary`, `content_html`, `content_text`, `content_url`, plus
  the summary fields

## How it works

`Mail22Client` calls endpoints observed in the 22.do web UI:

| Endpoint | Purpose | Auth |
|---|---|---|
| `GET /inbox` | Current mailbox domains (`serverDomains`) | none |
| `POST /action/mailbox/account` | Resolve mailbox info | none |
| `POST /action/mailbox/applyToken` | Issue a mailbox JWT | none (`uuid`) |
| `POST /action/mailbox/gmail` | Generate a guest Gmail alias | none |
| `POST /action/mailbox/microsoft` | Generate a guest Outlook/Hotmail alias | none |
| `POST /action/mailbox/message` | List messages | Bearer token |
| `POST /action/mailbox/deleteMessage` | Delete a message | Bearer token |
| `POST /action/mailbox/change` | New random mailbox | none |
| `POST /action/mailbox/delay` | Extend lifetime | none |
| `POST /action/mailbox/delete` | Delete mailbox | none |
| `GET /action/mailbox/stream` | New-mail SSE stream | token query param |
| `GET /content/{id}`, `/view/{token}` | Message body | none |

Please poll responsibly and avoid tight loops.

## Development

```bash
git clone https://github.com/proxy-arp/mail22.git
cd mail22
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'

pytest
ruff check .
ruff format .
```

## Releasing

The version lives in one place: `src/mail22/_version.py`.

1. Bump `__version__` (for example `0.2.0` → `0.3.0`; pre-releases such as
   `0.3.0rc1` are allowed) and add an entry to `CHANGELOG.md`.
2. Merge into `main`.

The [Release workflow](.github/workflows/publish-pypi.yml) then runs CI,
publishes the package to PyPI, and creates the `v<version>` tag and GitHub
release. Pushes that don't change the version publish nothing.

## License

[MIT](LICENSE)
