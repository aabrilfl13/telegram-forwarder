"""Build a compact daily digest of a feed topic and its comment topic.

Usage:
    uv run python app/summarize.py --day 2026-12-14 --dry-run
"""

import argparse
import asyncio
import os
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from db import _DEFAULT_URL
from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

load_dotenv()

# telegram_topic_id of each topic (stable across DBs, unlike topics.id)
FEED_TOPIC = int(os.environ["SUMMARY_FEED_TOPIC"])  # the analyst's posts
COMMENTS_TOPIC = int(os.environ["SUMMARY_COMMENTS_TOPIC"])  # the members' comments
TZ = ZoneInfo(os.getenv("SUMMARY_TZ", "Europe/Madrid"))

MIN_CHARS = 80  # comments this long are kept even without a ticker or replies
MIN_REPLIES = 2
MAX_CHARS = 600

_URL = re.compile(r"https?://(?:www\.)?([^/\s]+)\S*")
# A cashtag, or an all-caps word that is not a common Spanish word.
_CAPS = re.compile(r"\$[A-Za-z]{1,6}\b|\b[A-Z]{2,5}\b")
_NOT_TICKERS = set(
    "A AL CON DE DEL EL EN ES HA HAY LA LAS LO LOS ME MI NO NI O PERO POR QUE SE SI SU UN UNA Y YA YO "
    "AHORA ESTO ESO ESTA ESTE HOY JAJA OK XD TOP".split()
)


def _has_ticker(t: str) -> bool:
    return any(m.lstrip("$").upper() not in _NOT_TICKERS for m in _CAPS.findall(t))


def _utc_bounds(day: date) -> tuple[str, str]:
    """Local-day bounds as UTC strings in the stored `messages.date` format."""
    start = datetime.combine(day, time(), TZ).astimezone(timezone.utc)
    end = start + timedelta(days=1)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")


def _local_hm(stored: str) -> str:
    return datetime.fromisoformat(stored).replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%H:%M")


async def _fetch(conn, topic: int, start: str, end: str) -> list:
    rows = await conn.execute(
        text(
            """
            SELECT m.telegram_id, m.date, m.text, m.reply_to_telegram_id,
                   COALESCE(u.first_name, u.username, '?') AS author,
                   COALESCE(ru.first_name, ru.username) AS reply_author
            FROM messages m
            JOIN topics t ON t.id = m.topic_id
            LEFT JOIN telegram_users u ON u.id = m.user_id
            LEFT JOIN telegram_users ru ON ru.id = m.reply_to_user_id
            WHERE t.telegram_topic_id = :topic AND m.date >= :start AND m.date < :end
              AND m.text IS NOT NULL AND m.text != ''
            ORDER BY m.date
            """
        ),
        {"topic": topic, "start": start, "end": end},
    )
    return rows.all()


def render(rows, topic: int, keep=lambda r: True, merge: bool = True) -> list[str]:
    """One line per kept message, `HH:MM name: text`; `merge` joins runs by the same author."""
    lines, last = [], None
    for r in rows:
        if not keep(r):
            continue
        t = re.sub(r"\s+", " ", _URL.sub(r"<\1>", r.text)).strip()
        if len(t) > MAX_CHARS:
            t = t[:MAX_CHARS] + "…"
        if r.reply_to_telegram_id != topic and r.reply_author:  # topic root is not a real reply
            t = f"(→{r.reply_author}) {t}"
        if merge and last == r.author:
            lines[-1] += " / " + t
        else:
            lines.append(f"{_local_hm(r.date)} {r.author}: {t}")
        last = r.author
    return lines


def comment_filter(rows):
    # In forum topics every message replies to the topic root, so ignore that id.
    replies = Counter(r.reply_to_telegram_id for r in rows if r.reply_to_telegram_id != COMMENTS_TOPIC)
    return lambda r: len(r.text) >= MIN_CHARS or _has_ticker(r.text) or replies[r.telegram_id] >= MIN_REPLIES


async def build_digest(engine, day: date) -> tuple[str, dict]:
    start, end = _utc_bounds(day)
    async with engine.connect() as conn:
        feed = await _fetch(conn, FEED_TOPIC, start, end)
        comments = await _fetch(conn, COMMENTS_TOPIC, start, end)
    feed_lines = render(feed, FEED_TOPIC, merge=False)  # keep each alert's time
    comment_lines = render(comments, COMMENTS_TOPIC, comment_filter(comments))
    digest = (
        f"# Día {day.isoformat()} (hora {TZ.key})\n\n"
        f"## Canal del analista ({len(feed)} mensajes)\n" + "\n".join(feed_lines) + "\n\n"
        f"## Comentarios ({len(comments)} mensajes, filtrados)\n" + "\n".join(comment_lines) + "\n"
    )
    stats = {"feed_msgs": len(feed), "comment_msgs": len(comments), "comment_lines": len(comment_lines)}
    return digest, stats


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--day", type=date.fromisoformat, default=datetime.now(TZ).date() - timedelta(days=1))
    p.add_argument("--dry-run", action="store_true", help="print the digest and its size, call no API")
    args = p.parse_args()

    engine = create_async_engine(os.getenv("DATABASE_URL") or _DEFAULT_URL)
    digest, stats = await build_digest(engine, args.day)
    await engine.dispose()
    print(digest)
    print(f"-- {stats}, {len(digest)} chars")


if __name__ == "__main__":
    asyncio.run(main())
