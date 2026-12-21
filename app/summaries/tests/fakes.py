from datetime import date
from zoneinfo import ZoneInfo

from summaries.application.ports import SummaryModel, SummaryRepository
from summaries.domain.entities import ChatMessage, Person, Topic, Topics, Usage

TOPICS = Topics((Topic(1, "Canal del analista", "posts"), Topic(2, "Comentarios", "chat")), ZoneInfo("Europe/Madrid"))
SUMMARY = {
    "animo": "mixto",
    "titular": "t",
    "entradilla": "e",
    "operaciones": [],
    "acciones": [],
    "conexiones": [],
    "temas": [],
    "destacado": None,
}


def chat(
    id: int,
    date: str,
    text: str,
    author: str = "Ana",
    reply_to: int = 2,
    reply_author: str | None = None,
    user_id: int | None = None,
):
    return ChatMessage(id, date, text, reply_to, author, reply_author, user_id)


class FakeRepo(SummaryRepository):
    def __init__(self, by_topic: dict[int, list[ChatMessage]] | None = None, people: list[Person] = ()) -> None:
        self.by_topic = by_topic or {}
        self.persons = list(people)
        self.saved: dict[str, dict] = {}

    async def messages(self, topic: int, start: str, end: str) -> list[ChatMessage]:
        return [m for m in self.by_topic.get(topic, []) if start <= m.date < end]

    async def people(self, topics: list[int], start: str, end: str) -> int:
        return len({m.author for t in topics for m in await self.messages(t, start, end)})

    async def users(self, keys: list[str]) -> list[Person]:
        return [p for p in self.persons if any(p.matches(k) for k in keys)]

    async def topic_names(self, topics: list[int]) -> dict[int, str]:
        return {}

    async def save(self, day: date, summary: dict, usage: Usage) -> None:
        self.saved[day.isoformat()] = summary

    async def summaries(self) -> dict[str, dict]:
        return self.saved


class FakeModel(SummaryModel):
    def __init__(self, name: str, answer: dict | Exception | None = None, configured: bool = True) -> None:
        self.name = name
        self.answer = answer
        self._configured = configured
        self.calls = 0

    def configured(self) -> bool:
        return self._configured

    async def summarize(self, digest: str) -> tuple[dict, Usage]:
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer, Usage(self.name, 1, 2)
