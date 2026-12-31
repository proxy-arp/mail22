"""Create a temporary mailbox and print the first message it receives.

Run:
    pip install mail22
    python examples/basic.py
"""

from mail22 import Mail22Client, TimeoutError


def main() -> None:
    with Mail22Client() as client:
        mailbox = client.create_mailbox()
        print(f"Mailbox:   {mailbox.email}")
        print(f"Time left: {mailbox.time_left} seconds")
        print("\nSend an email to this address. Waiting up to 2 minutes...")

        try:
            message = client.wait_for_message(mailbox, timeout=120, interval=5)
        except TimeoutError:
            print("No message received.")
            return

        print(f"\nFrom:    {message.from_address}")
        print(f"Subject: {message.subject}")
        print(f"Time:    {message.received_at}")

        full = client.fetch_message_content(message)
        print("\n" + (full.content_text or "")[:1000])


if __name__ == "__main__":
    main()
