"""Basic usage example for mail22.

Run:
    python examples/basic.py
"""

from mail22 import Mail22Client


def main() -> None:
    client = Mail22Client()

    # Create a random mailbox
    mailbox = client.create_mailbox()
    print("Created mailbox:")
    print("  email:", mailbox.email)
    print("  domain:", mailbox.domain)
    print("  time_left:", mailbox.time_left, "seconds")

    # List messages (usually empty for a fresh mailbox)
    messages = client.list_messages(mailbox)
    print(f"\nInbox: {len(messages)} message(s)")
    for msg in messages:
        print(f"- {msg.received_at} | {msg.from_address} | {msg.subject} ({msg.message_id})")

    print("\nSend an email to the address above, then wait for it...")
    try:
        msg = client.wait_for_message(mailbox, timeout=60, interval=5)
    except TimeoutError:
        print("No message received within timeout.")
        return

    print("\nNew message:")
    print("  from:", msg.from_address)
    print("  subject:", msg.subject)
    print("  id:", msg.message_id)

    # Fetch content page (best-effort)
    full = client.fetch_message_content(msg)
    print("\nContent preview:")
    print((full.content_text or "")[:800])


if __name__ == "__main__":
    main()
