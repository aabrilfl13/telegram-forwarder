import logging
from datetime import date

from summaries.application.ports import SummaryModel, SummaryRepository
from summaries.domain.digest import build_digest, utc_bounds
from summaries.domain.entities import ChatMessage, Topics, Usage
from summaries.domain.errors import NoMessages, NoSummary
from summaries.domain.report import day_report

logger = logging.getLogger("summaries")


class DailySummaries:
    """Summarize a day of the feed and comment topics, and gather the report of the last days."""

    def __init__(self, repo: SummaryRepository, models: list[SummaryModel], topics: Topics) -> None:
        """`models` are tried in order: the first that answers wins."""
        self.repo = repo
        self.models = models
        self.topics = topics

    async def _day(self, day: date) -> tuple[list[ChatMessage], list[ChatMessage]]:
        start, end = utc_bounds(day, self.topics.tz)
        return await self.repo.messages(self.topics.feed, start, end), await self.repo.messages(
            self.topics.comments, start, end
        )

    async def digest(self, day: date) -> tuple[str, dict[str, int]]:
        return build_digest(day, self.topics, *await self._day(day))

    async def summarize_day(self, day: date, save: bool = True) -> tuple[dict, Usage]:
        """Summarize `day` with the first model that works and, if `save`, store it."""
        digest, stats = await self.digest(day)
        if not stats["feed_msgs"] and not stats["comment_msgs"]:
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

    async def report(self, days: int) -> dict | None:
        """The last `days` stored summaries, newest first, with each day's counts and messages; None if none."""
        stored = await self.repo.summaries()
        picked = sorted(stored, reverse=True)[:days]
        if not picked:
            return None
        out = []
        for d in picked:
            day = date.fromisoformat(d)
            feed, comments = await self._day(day)
            people = await self.repo.people(self.topics.comments, *utc_bounds(day, self.topics.tz))
            out.append(day_report(day, stored[d], self.topics, feed, comments, people))
        return {"days": out}
