import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from shared.database import database_url
from sqlalchemy.ext.asyncio import create_async_engine

from summaries.application.ports import SummaryModel
from summaries.application.services import DailySummaries
from summaries.domain.entities import Topics
from summaries.infrastructure.claude_code import ClaudeCode
from summaries.infrastructure.nemotron import Nemotron
from summaries.infrastructure.repository import SqlAlchemySummaryRepository

load_dotenv()


def topics_from_env() -> Topics:
    return Topics(
        # telegram_topic_id of each topic (stable across DBs, unlike topics.id)
        feed=int(os.environ["SUMMARY_FEED_TOPIC"]),  # the analyst's posts
        comments=int(os.environ["SUMMARY_COMMENTS_TOPIC"]),  # the members' comments
        tz=ZoneInfo(os.getenv("SUMMARY_TZ", "Europe/Madrid")),
    )


def models_from_env() -> list[SummaryModel]:
    """Claude Code and Nemotron, `SUMMARY_PROVIDER` (`claude` or `nvidia`) first."""
    models = [
        ClaudeCode(os.getenv("SUMMARY_MODEL", "sonnet")),
        Nemotron(
            os.getenv("NVIDIA_API_KEY"),
            os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-super-120b-a12b"),
            os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        ),
    ]
    first = os.getenv("SUMMARY_PROVIDER", "claude")
    return sorted(models, key=lambda m: m.name != first)


@asynccontextmanager
async def daily_summaries() -> AsyncIterator[DailySummaries]:
    """The service wired to `DATABASE_URL` and the models from the environment; closes the engine after."""
    engine = create_async_engine(database_url())
    topics = topics_from_env()
    try:
        yield DailySummaries(SqlAlchemySummaryRepository(engine, topics.comments), models_from_env(), topics)
    finally:
        await engine.dispose()
