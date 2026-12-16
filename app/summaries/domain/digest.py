"""Turn a day of messages into a compact digest: what the model reads instead of every message."""

import re
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from summaries.domain.entities import ChatMessage, Topics

MIN_CHARS = 80  # comments this long are kept even without a ticker or replies
MIN_REPLIES = 2
MAX_CHARS = 600
DAY_START = time(5)  # a "day" runs 05:00 to 05:00 local, so the chat's late night stays with its day

_URL = re.compile(r"https?://(?:www\.)?([^/\s]+)\S*")
# A cashtag, or an all-caps word that is not a common Spanish word.
CAPS = re.compile(r"\$[A-Za-z]{1,6}\b|\b[A-Z]{2,5}\b")
NOT_TICKERS = set(
    "A AL CON DE DEL EL EN ES HA HAY LA LAS LO LOS ME MI NO NI O PERO POR QUE SE SI SU UN UNA Y YA YO "
    "AHORA ESTO ESO ESTA ESTE HOY JAJA OK XD TOP".split()
)


def has_ticker(t: str) -> bool:
    return any(m.lstrip("$").upper() not in NOT_TICKERS for m in CAPS.findall(t))


def utc_bounds(day: date, tz: ZoneInfo) -> tuple[str, str]:
    """Bounds of `day` (from `DAY_START` to `DAY_START` the next day, local) as UTC strings in the stored
    `messages.date` format."""
    start = datetime.combine(day, DAY_START, tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), DAY_START, tz).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")


def local_hm(stored: str, tz: ZoneInfo) -> str:
    return datetime.fromisoformat(stored).replace(tzinfo=timezone.utc).astimezone(tz).strftime("%H:%M")


def is_reply(m: ChatMessage, topic: int) -> bool:
    """In forum topics every message replies to the topic root; only a reply to another message counts."""
    return m.reply_to_telegram_id != topic and bool(m.reply_author)


def render(
    rows: list[ChatMessage],
    topic: int,
    tz: ZoneInfo,
    keep: Callable[[ChatMessage], bool] = lambda m: True,
    merge: bool = True,
) -> list[str]:
    """One line per kept message, `HH:MM name: text`; `merge` joins runs by the same author."""
    lines, last = [], None
    for r in rows:
        if not keep(r):
            continue
        t = re.sub(r"\s+", " ", _URL.sub(r"<\1>", r.text)).strip()
        if len(t) > MAX_CHARS:
            t = t[:MAX_CHARS] + "…"
        if is_reply(r, topic):
            t = f"(→{r.reply_author}) {t}"
        if merge and last == r.author:
            lines[-1] += " / " + t
        else:
            lines.append(f"{local_hm(r.date, tz)} {r.author}: {t}")
        last = r.author
    return lines


def comment_filter(rows: list[ChatMessage], topic: int) -> Callable[[ChatMessage], bool]:
    """Keep long comments, ones naming a ticker, and ones that got replies."""
    replies = Counter(r.reply_to_telegram_id for r in rows if r.reply_to_telegram_id != topic)
    return lambda r: len(r.text) >= MIN_CHARS or has_ticker(r.text) or replies[r.telegram_id] >= MIN_REPLIES


def build_digest(day: date, topics: Topics, rows: dict[int, list[ChatMessage]]) -> tuple[str, dict[str, int]]:
    """One section per topic: every post of a `posts` topic, the filtered messages of a `chat` one."""
    sections, stats = [], {"msgs": 0, "lines": 0}
    for t in topics.items:
        msgs = rows[t.id]
        if t.posts:
            lines = render(msgs, t.id, topics.tz, merge=False)  # keep each alert's time
            head = f"## {t.label}: {len(msgs)} mensajes"
        else:
            lines = render(msgs, t.id, topics.tz, comment_filter(msgs, t.id))
            head = f"## {t.label}: {len(msgs)} mensajes, filtrados"
        sections.append(head + "\n" + "\n".join(lines) + "\n")
        stats["msgs"] += len(msgs)
        stats["lines"] += len(lines)
    start = DAY_START.strftime("%H:%M")
    head = f"# Día {day.isoformat()}, de {start} a {start} del día siguiente (hora {topics.tz.key})"
    return head + "\n\n" + "\n".join(sections), stats
