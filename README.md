# mail22

`mail22` is a small Python library for working with [22.do](https://22.do/) temporary mailboxes **without the 22.do API key**.

It uses the same public web endpoints used by the 22.do inbox page (`/action/mailbox/*`) via `requests`.

> Unofficial project. Not affiliated with 22.do.

## Features

- Create/attach a temporary mailbox (random or custom local-part/domain)
- Obtain and refresh mailbox access tokens automatically
- List inbox messages
- Wait for a message (polling helper)
- Delete a message / delete mailbox / extend mailbox lifetime
- Low-level SSE stream helper for new-mail events
- No browser automation, no 22.do API key

## Install

From source (this repo):

```bash
pip install -e .
```

Or just copy the `mail22/` package into your project (depends on `requests`).

## Quick start

```python
from mail22 import Mail22Client

client = Mail22Client()

# Create a random mailbox
mailbox = client.create_mailbox()
print("Mailbox:", mailbox.email)

# ... use mailbox.email for a signup / verification ...

# Poll for a new message
summary = client.wait_for_message(mailbox, timeout=120, interval=5)
print("From:", summary.from_address)
print("Subject:", summary.subject)
print("Message ID:", summary.message_id)

# Fetch the public message content page (best-effort)
msg = client.fetch_message_content(summary)
print(msg.content_text[:500])
```

## Custom address

```python
from mail22 import Mail22Client

client = Mail22Client()

# Use a specific address on a known 22.do domain
mailbox = client.create_mailbox("my-test-name@linshiyou.com")
print(mailbox.email)
```

Known domains at the time of writing (the site may change these):

```python
from mail22 import DEFAULT_DOMAINS
print(DEFAULT_DOMAINS)
```

## API overview

### Client

```python
Mail22Client(
    base_url="https://22.do",
    timeout=20.0,
    uuid=None,        # stable device id; random if omitted
    domains=None,     # domain list used by random_email()
)
```

### Mailbox methods

- `random_email(domain=None, local_part=None) -> str`
- `create_mailbox(email=None, domain=None) -> Mailbox`
- `get_account(email) -> Mailbox`
- `apply_token(email) -> dict`
- `ensure_token(mailbox) -> Mailbox`
- `change_mailbox(mailbox) -> Mailbox` (switch to a new random mailbox)
- `delay_mailbox(mailbox) -> int` (extend lifetime, returns seconds left)
- `delete_mailbox(mailbox, language="en-US") -> dict`

### Message methods

- `list_messages(mailbox, since=0) -> list[MessageSummary]`
- `wait_for_message(mailbox, timeout=120, interval=5, since=0, predicate=None) -> MessageSummary`
- `get_message(message_or_id, mailbox=None) -> Message`
- `fetch_message_content(message_or_id) -> Message` (fetches `/content/{messageId}`)
- `delete_message(mailbox, message_or_id) -> dict`
- `stream_events(mailbox) -> Iterator[dict]` (SSE; yields `{"event": ..., "data": ...}`)

## Models

### `Mailbox`

Fields: `email`, `account`, `domain`, `type`, `time_left`, `token`, `token_expires_at`.

### `MessageSummary`

Returned by `list_messages()` / `wait_for_message()`.

Fields: `message_id`, `subject`, `from_address`, `to`, `time`, `expire_time`.

Properties: `id`, `received_at` (UTC datetime), `expires_at`.

### `Message`

Wraps a `MessageSummary` and may include fetched content:

- `content_html`
- `content_text` (simple HTML-to-text extraction)
- `content_url`

## How it works

The 22.do web UI uses these endpoints:

| Endpoint | Purpose | Auth |
|---|---|---|
| `POST /action/mailbox/account` | Resolve mailbox info | no |
| `POST /action/mailbox/applyToken` | Get mailbox JWT token | no (needs `uuid`) |
| `POST /action/mailbox/message` | List messages | `Authorization: Bearer <token>` |
| `POST /action/mailbox/change` | Get a new random mailbox | no |
| `POST /action/mailbox/delay` | Extend mailbox lifetime | no |
| `POST /action/mailbox/deleteMessage` | Delete message | `Authorization: Bearer <token>` |
| `GET /action/mailbox/stream` | New mail SSE stream | token query param |

The library handles the token flow automatically.

## Notes / limitations

- This is an **unofficial** client based on observed web endpoints; 22.do may change them at any time.
- Message listing returns metadata (subject/from/time/id). Full message body fetching uses the public content page and may be limited depending on 22.do behavior.
- Be respectful: do not hammer the service with tight polling loops.
- For production/commercial use, consider the official 22.do API documented at https://22.do/document.

## License

MIT
