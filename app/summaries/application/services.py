import logging
from datetime import date

from summaries.application.ports import SummaryModel, SummaryRepository
from summaries.domain.digest import build_digest, utc_bounds
from summaries.domain.entities import ChatMessage, Topics, Usage
from summaries.domain.errors import NoMessages, NoSummary
from summaries.domain.report import day_entry, day_report

logger = logging.getLogger("summaries")


class DailySummaries:
    """Summarize a day of all the configured topics together, and gather the report of the last days."""

    def __init__(self, repo: SummaryRepository, models: list[SummaryModel], topics: Topics) -> None:
        """`models` are tried in order: the first that answers wins."""
        self.repo = repo
        self.models = models
        self.topics = topics

    async def _day(self, day: date) -> dict[int, list[ChatMessage]]:
        start, end = utc_bounds(day, self.topics.tz, self.topics.day_start)
        return {t.id: await self.repo.messages(t.id, start, end) for t in self.topics.items}

    async def digest(self, day: date) -> tuple[str, dict[str, int]]:
        return build_digest(day, self.topics, await self._day(day))

    async def summarize_day(self, day: date, save: bool = True) -> tuple[dict, Usage]:
        """Summarize `day` with the first model that works and, if `save`, store it."""
        digest, stats = await self.digest(day)
        if not stats["msgs"]:
            raise NoMessages(f"No messages on {day}")
        summary, usage = await self._summarize(digest)
        if save:
            await self.repo.save(day, summary, usage)
        return summary, usage

    async def _summarize(self, digest: str) -> tuple[dict, Usage]:
        errors = []
        for model in self.models:
            if not model.configured():
                errors.append(f"{model.name}: not configured")
                continue
            try:
                return await model.summarize(digest)
            except Exception as e:  # any failure moves on to the next model
                logger.warning(f"{model.name} failed: {e}")
                errors.append(f"{model.name}: {e}")
        raise NoSummary("No summary. " + "; ".join(errors))

    async def report(self, days: int, pick: date | None = None) -> dict | None:
        """The last `days` stored summaries and `pick` if stored, newest first, with each day's counts and messages,
        plus a short entry for every stored day under "all"; None if none."""
        stored = await self.repo.summaries()
        every = sorted(stored, reverse=True)
        picked = every[:days]
        if pick and pick.isoformat() in stored and pick.isoformat() not in picked:
            picked = sorted([*picked, pick.isoformat()], reverse=True)
        if not picked:
            return None
        analysts = await self.repo.users(sorted({k for t in self.topics.tabs for k in t.analysts}))
        out = []
        for d in picked:
            day = date.fromisoformat(d)
            people = await self.repo.people(self.topics.chats, *utc_bounds(day, self.topics.tz, self.topics.day_start))
            out.append(day_report(day, stored[d], self.topics, await self._day(day), people, analysts))
        return {"days": out, "all": [day_entry(date.fromisoformat(d), stored[d]) for d in every]}
