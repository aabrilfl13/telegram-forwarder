from abc import ABC, abstractmethod
from datetime import date

from summaries.domain.entities import ChatMessage, Person, Usage


class SummaryModel(ABC):
    """A language model that turns a digest into a summary matching `SUMMARY_SCHEMA`."""

    name: str

    @abstractmethod
    def configured(self) -> bool:
        """Whether it can be called here (credentials or binary present)."""

    @abstractmethod
    async def summarize(self, digest: str) -> tuple[dict, Usage]: ...


class SummaryRepository(ABC):
    """Reads the archived messages and keeps the daily summaries."""

    @abstractmethod
    async def messages(self, topic: int, start: str, end: str) -> list[ChatMessage]:
        """Text messages of a topic between two UTC times, oldest first."""

    @abstractmethod
    async def people(self, topics: list[int], start: str, end: str) -> int:
        """How many different users wrote in any of these topics between two UTC times."""

    @abstractmethod
    async def users(self, keys: list[str]) -> list[Person]:
        """The users whose id, username, first name or full name is one of `keys`, case ignored."""

    @abstractmethod
    async def topic_names(self, topics: list[int]) -> dict[int, str]:
        """The stored title of each topic that has one."""

    @abstractmethod
    async def save(self, day: date, summary: dict, usage: Usage) -> None: ...

    @abstractmethod
    async def summaries(self) -> dict[str, dict]:
        """The newest stored summary of each day, by ISO day."""
