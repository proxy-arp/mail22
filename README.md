# mail22

A small, typed Python client for [22.do](https://22.do/) temporary mailboxes.

`mail22` uses the public web endpoints behind the 22.do inbox page (`/action/mailbox/*`) via `requests`.
It does **not** require a 22.do API key.

> **Unofficial project.** Not affiliated with 22.do. The underlying web endpoints may change at any time.

## Features

- Create or attach a temporary mailbox (random or specific address)
- Automatic mailbox token handling
- List inbox messages
- Poll for incoming messages with `wait_for_message()`
- Best-effort message content fetch from `/content/{messageId}`
- Delete messages / delete mailbox / extend mailbox lifetime
- Low-level SSE event stream helper
- Typed models and simple exceptions
- `requests`-only runtime dependency

## Installation

```bash
pip install mail22
```

From source:

```bash
git clone https://github.com/Anatoliy/mail22.git
cd mail22
pip install -e .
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

### Use a specific address

```python
mailbox = client.create_mailbox("my-test@linshiyou.com")
```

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

## API

### `Mail22Client`

```python
Mail22Client(
    base_url="https://22.do",
    timeout=20.0,
    session=None,
    user_agent="mail22/0.1.0 (+https://github.com/Anatoliy/mail22)",
    uuid=None,
    domains=None,
)
```

Methods:

| Method | Description |
|---|---|
| `random_email(domain=None, local_part=None)` | Generate a random address |
| `create_mailbox(email=None, domain=None)` | Resolve address and obtain token |
| `get_account(email)` | Resolve mailbox metadata |
| `apply_token(email)` | Request mailbox JWT token |
| `ensure_token(mailbox)` | Refresh token when missing/expired |
| `list_messages(mailbox, since=0)` | List inbox messages |
| `wait_for_message(mailbox, timeout=120, interval=5, since=0, predicate=None)` | Poll until a matching message arrives |
| `get_message(message_or_id, mailbox=None)` | Normalize/resolve a message |
| `fetch_message_content(message_or_id)` | Fetch `/content/{messageId}` (best-effort) |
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

The client uses endpoints observed from the 22.do web UI:

| Endpoint | Purpose | Auth |
|---|---|---|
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
- For official/commercial API access, see [22.do API docs](https://22.do/document).

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
pytest
```

## License

[MIT](LICENSE)
