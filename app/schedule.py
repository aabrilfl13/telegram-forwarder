"""RQ cron config: `rq cron --url $REDIS_URL schedule.py`. Times are in the container's local time (UTC)."""

import os

from jobs import QUEUE, daily_summary
from rq import cron

# 06:00 UTC is 07:00 in Madrid in winter and 08:00 in summer.
cron.register(daily_summary, QUEUE, cron=os.getenv("SUMMARY_CRON", "0 6 * * *"), job_timeout=600)
