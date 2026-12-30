"""Basic usage example for mail22.

Run:
    pip install -e .
    python examples/basic.py
"""

from mail22 import Mail22Client


def main() -> None:
    with Mail22Client() as client:
        mailbox = client.create_mailbox()
        print("Mailbox:", mailbox.email)
        print("Time left:", mailbox.time_left, "seconds")
        print()
        print("Send an email to this address and wait...")

        try:
            message = client.wait_for_message(mailbox, timeout=120, interval=5)
        except TimeoutError:
            print("No message received within the timeout.")
            return

        print("New message:")
        print("  From:", message.from_address)
        print("  Subject:", message.subject)
        print("  Time:", message.received_at)

        full = client.fetch_message_content(message)
        print()
        print("Content preview:")
        print((full.content_text or "")[:1000])


if __name__ == "__main__":
    main()
