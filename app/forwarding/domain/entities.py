from dataclasses import dataclass, field

# Identifies a message on both sides of a forward, e.g. ("user", date, user_id) or ("channel", message_id).
Fingerprint = tuple


@dataclass(frozen=True)
class Route:
    """Where a source forum thread goes. `enabled` forwards new messages, `populate` backfills old ones."""

    src_thread: int
    dest_thread: int
    enabled: bool = False
    populate: bool = False


@dataclass(frozen=True)
class IncomingMessage:
    """A message from the source chat, as the use cases need it."""

    id: int
    thread_id: int  # 1 is the forum's General topic
    reply_to_id: int | None
    pinned: bool
    is_service: bool
    fingerprint: Fingerprint | None
    preview: str  # one line for the logs
    raw: object = field(default=None, compare=False, repr=False)  # the transport's message, archived as is
