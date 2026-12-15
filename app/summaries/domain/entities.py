from dataclasses import dataclass
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class ChatMessage:
    """A text message of a topic, as the digest and the report read it."""

    telegram_id: int
    date: str  # UTC, "YYYY-MM-DD HH:MM:SS" as stored
    text: str
    reply_to_telegram_id: int | None
    author: str
    reply_author: str | None


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Topics:
    """Which forum topics are summarized (their `telegram_topic_id`), and the time zone of a "day"."""

    feed: int  # the analyst's alerts
    comments: int  # the members' chat
    tz: ZoneInfo
