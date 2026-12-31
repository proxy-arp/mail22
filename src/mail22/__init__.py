"""mail22 - unofficial Python client for 22.do temporary mailboxes.

Mail22Client uses the 22.do website's guest endpoints through requests.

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

from ._version import __version__
from .client import DEFAULT_BASE_URL, Mail22Client
from .errors import APIError, AuthenticationError, Mail22Error, NotFoundError, TimeoutError
from .models import Mailbox, Message, MessageSummary

__all__ = [
    "DEFAULT_BASE_URL",
    "APIError",
    "AuthenticationError",
    "Mail22Client",
    "Mail22Error",
    "Mailbox",
    "Message",
    "MessageSummary",
    "NotFoundError",
    "TimeoutError",
    "__version__",
]
