"""Background jobs, run by an RQ worker on the forwarder's Redis.

    rq worker --url $REDIS_URL summaries     # runs the jobs
    rq cron --url $REDIS_URL schedule.py     # enqueues them on schedule

Enqueue one by hand (e.g. to redo a day):
    python -c "import jobs; jobs.enqueue_summary('2026-12-14')"
"""

import asyncio
import os
from datetime import date, datetime, timedelta

from redis import Redis
from rq import Queue
from shared.database import DEFAULT_URL as _DEFAULT_URL
from sqlalchemy.ext.asyncio import create_async_engine
from summarize import TZ, summarize_day

QUEUE = "summaries"


async def _summarize(day: date) -> dict:
    engine = create_async_engine(os.getenv("DATABASE_URL") or _DEFAULT_URL)
    try:
        result, _ = await summarize_day(engine, day)
        return result
    finally:
        await engine.dispose()


def daily_summary(day: str | None = None) -> dict:
    """Summarize and store `day` (YYYY-MM-DD), by default yesterday in `SUMMARY_TZ`."""
    d = date.fromisoformat(day) if day else datetime.now(TZ).date() - timedelta(days=1)
    try:
        return asyncio.run(_summarize(d))
    except SystemExit as e:  # the CLI's exit would kill the worker's work horse; fail the job instead
        raise RuntimeError(str(e)) from None


def enqueue_summary(day: str | None = None):
    redis = Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"))
    return Queue(QUEUE, connection=redis).enqueue(daily_summary, day, job_timeout=600)
