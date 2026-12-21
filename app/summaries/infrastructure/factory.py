import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from shared.database import database_url
from shared.jsonc import read_jsonc
from sqlalchemy.ext.asyncio import create_async_engine

from summaries.application.ports import SummaryModel
from summaries.application.services import DailySummaries
from summaries.domain.entities import Tab, Topic, Topics
from summaries.infrastructure.claude_code import ClaudeCode
from summaries.infrastructure.nemotron import Nemotron
from summaries.infrastructure.repository import SqlAlchemySummaryRepository

load_dotenv()


TOPICS_FILE = Path(os.getenv("SUMMARY_TOPICS_FILE", Path(__file__).parents[2] / "data" / "summary_topics.jsonc"))


def topics_from_env(path: Path = TOPICS_FILE) -> Topics:
    """The topics and report tabs in `data/summary_topics.jsonc`; without that file, the two `SUMMARY_*_TOPIC`
    env vars and no tabs. The day starts at `SUMMARY_DAY_START_HOUR` (default 5) in `SUMMARY_TZ`."""
    tabs: tuple[Tab, ...] = ()
    if path.exists():
        conf = read_jsonc(path)
        items = tuple(
            Topic(int(e["topic"]), e.get("name", ""), e.get("kind", "chat"), e.get("strategy", ""))
            for e in conf["summary_topics"]
        )
        if not items:
            raise ValueError(f"{path} lists no topics")
        tabs = tuple(
            Tab(e["name"], tuple(int(t) for t in e.get("topics", ())), tuple(str(a) for a in e.get("analysts", ())))
            for e in conf.get("tabs", ())
        )
    else:
        items = (
            Topic(int(os.environ["SUMMARY_FEED_TOPIC"]), "Canal del analista", "posts"),
            Topic(int(os.environ["SUMMARY_COMMENTS_TOPIC"]), "Comentarios", "chat"),
        )
    day_start = time(int(os.getenv("SUMMARY_DAY_START_HOUR", "5")))  # 0 to 23, local time
    return Topics(items, ZoneInfo(os.getenv("SUMMARY_TZ", "Europe/Madrid")), day_start, tabs)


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
        anchor = (topics.chats or [topics.items[0].id])[0]  # the topic `analyses` rows hang from
        repo = SqlAlchemySummaryRepository(engine, anchor)
        topics = topics.named(await repo.topic_names([t.id for t in topics.items]))
        yield DailySummaries(repo, models_from_env(), topics)
    finally:
        await engine.dispose()
