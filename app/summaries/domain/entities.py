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
class Topic:
    """A forum topic that goes into the summary."""

    id: int  # its `telegram_topic_id`, stable across DBs unlike `topics.id`
    name: str
    kind: str  # "posts": every message is kept (an analyst's alerts); "chat": only the meaningful ones

    @property
    def posts(self) -> bool:
        return self.kind == "posts"


@dataclass(frozen=True)
class Topics:
    """The topics summarized together, and the time zone of a "day"."""

    items: tuple[Topic, ...]
    tz: ZoneInfo

    @property
    def chats(self) -> list[int]:
        return [t.id for t in self.items if not t.posts]
