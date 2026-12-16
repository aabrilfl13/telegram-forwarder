"""RQ cron config, from `app/`: `rq cron --url $REDIS_URL summaries/interface/schedule.py`.

Times are in the container's local time (UTC).
"""

import os

from rq import cron

from summaries.interface.jobs import QUEUE, daily_summary

# 06:00 UTC is 07:00 in Madrid in winter and 08:00 in summer: after 05:00, when yesterday's day closes.
cron.register(daily_summary, QUEUE, cron=os.getenv("SUMMARY_CRON", "0 6 * * *"), job_timeout=600)
