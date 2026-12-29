"""mail22 - unofficial Python client for 22.do temporary mailboxes.

This library uses the public web endpoints used by https://22.do/ (not the
official 22.do API which requires an API key). It is intended for automation,
testing, and privacy-friendly signups.

Quick start::

    from mail22 import Mail22Client

    client = Mail22Client()
    mailbox = client.create_mailbox()  # random mailbox
    print(mailbox.email)

    # wait for a message
    msg = client.wait_for_message(mailbox, timeout=120)
    print(msg.subject, msg.from_address)
    full = client.get_message(msg)
    print(full.text)
"""

from .client import Mail22Client
from .errors import Mail22Error, AuthenticationError, APIError, NotFoundError
from .models import Mailbox, MessageSummary, Message

__all__ = [
    "Mail22Client",
    "Mail22Error",
    "AuthenticationError",
    "APIError",
    "NotFoundError",
    "Mailbox",
    "MessageSummary",
    "Message",
]

__version__ = "0.1.0"
