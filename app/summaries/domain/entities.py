from dataclasses import dataclass, replace
from datetime import time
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
    user_id: int | None = None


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
    strategy: str = ""  # the trading horizon it follows, e.g. "intradía", "medio plazo"

    def __post_init__(self) -> None:
        if self.kind not in ("posts", "chat"):
            raise ValueError(f"Topic {self.id}: kind must be 'posts' or 'chat', not {self.kind!r}")

    @property
    def label(self) -> str:
        return f"{self.name} (estrategia: {self.strategy})" if self.strategy else self.name

    @property
    def posts(self) -> bool:
        return self.kind == "posts"


@dataclass(frozen=True)
class Tab:
    """A tab of the report: a trading horizon, the topics that feed it and the analysts to follow in it."""

    name: str
    topics: tuple[int, ...]  # `telegram_topic_id`s
    analysts: tuple[str, ...] = ()  # Telegram username, user id or display name, as `Person.matches` reads them


@dataclass(frozen=True)
class Person:
    """A Telegram user, as the report shows an analyst."""

    id: int
    username: str | None
    first_name: str | None
    last_name: str | None

    @property
    def name(self) -> str:
        return " ".join(filter(None, (self.first_name, self.last_name))) or self.username or str(self.id)

    def matches(self, key: str) -> bool:
        """`key` is this user's id, `@username` or `username`, first name or full name, case ignored."""
        k = key.strip().lstrip("@").casefold()
        names = {str(self.id), self.username, self.first_name, self.name}
        return k in {n.strip().casefold() for n in names if n}


@dataclass(frozen=True)
class Topics:
    """The topics summarized together, the report's tabs, and the time zone and start hour of a "day"."""

    items: tuple[Topic, ...]
    tz: ZoneInfo
    day_start: time = time(5)  # a "day" runs from this local time to the same time the next day
    tabs: tuple[Tab, ...] = ()

    def named(self, names: dict[int, str]) -> "Topics":
        """The same topics with their current titles from `names`; else the configured name, else the id."""
        items = tuple(replace(t, name=names.get(t.id) or t.name or f"Tema {t.id}") for t in self.items)
        return replace(self, items=items)

    @property
    def chats(self) -> list[int]:
        return [t.id for t in self.items if not t.posts]
