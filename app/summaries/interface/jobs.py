"""Background jobs, run by an RQ worker on the forwarder's Redis (from `app/`):

    rq worker --url $REDIS_URL summaries                          # runs the jobs
    rq cron --url $REDIS_URL summaries/interface/schedule.py      # enqueues them on schedule

Enqueue one by hand (e.g. to redo a day):
    python -c "from summaries.interface import jobs; jobs.enqueue_summary('2026-12-14')"
"""

import asyncio
import os
from datetime import date, datetime, timedelta

from redis import Redis
from rq import Queue
from rq.job import Job

from summaries.infrastructure.factory import daily_summaries, topics_from_env

QUEUE = "summaries"


async def _summarize(day: date) -> dict:
    async with daily_summaries() as service:
        summary, _ = await service.summarize_day(day)
        return summary


def daily_summary(day: str | None = None) -> dict:
    """Summarize and store `day` (YYYY-MM-DD), by default yesterday in `SUMMARY_TZ`."""
    d = date.fromisoformat(day) if day else datetime.now(topics_from_env().tz).date() - timedelta(days=1)
    return asyncio.run(_summarize(d))


def enqueue_summary(day: str | None = None) -> Job:
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"))
    return Queue(QUEUE, connection=redis).enqueue(daily_summary, day, job_timeout=600)
