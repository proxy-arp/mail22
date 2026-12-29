"""mail22 - unofficial Python client for 22.do temporary mailboxes.

The package uses the public web endpoints behind https://22.do/ and does not
require a 22.do API key.

Basic usage::

    from mail22 import Mail22Client

    with Mail22Client() as client:
        mailbox = client.create_mailbox()
        print(mailbox.email)

        message = client.wait_for_message(mailbox, timeout=120)
        full = client.fetch_message_content(message)
        print(full.subject)
        print(full.content_text)

"""

from .client import DEFAULT_BASE_URL, DEFAULT_DOMAINS, Mail22Client
from .errors import APIError, AuthenticationError, Mail22Error, NotFoundError, TimeoutError
from .models import Mailbox, Message, MessageSummary

__all__ = [
    "Mail22Client",
    "Mailbox",
    "Message",
    "MessageSummary",
    "Mail22Error",
    "APIError",
    "AuthenticationError",
    "NotFoundError",
    "TimeoutError",
    "DEFAULT_BASE_URL",
    "DEFAULT_DOMAINS",
]

__version__ = "0.1.0"
