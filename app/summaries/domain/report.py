"""What the report page shows for one day, computed from the stored summary and the day's messages."""

import re
from collections import Counter
from datetime import date
from zoneinfo import ZoneInfo

from summaries.domain.digest import CAPS, NOT_TICKERS, is_reply, local_hm
from summaries.domain.entities import ChatMessage, Person, Tab, Topics

# Names the chat uses instead of the ticker. Tickers of 1-2 letters match only in capitals.
ALIASES = {
    "ORCL": "oracle|orcl",
    "NVDA": "nvidia|nvda",
    "AVGO": "avgo|broadcom",
    "SPCX": "spcx|space ?x|space|musk",
    "NFLX": "netflix|nflx",
    "FN": "\\bFN\\b|fabrinet",
    "MDB": "mdb|mongo\\w*",
}
_NOT_TICKERS_REPORT = NOT_TICKERS | set("IA FED CEO EEUU USA USD EUR ETF IPC BPA PER CAPEX TP SL BE PDF IPO".split())
TOP_TICKERS = 8
_WEEKDAYS = "lunes martes miércoles jueves viernes sábado domingo".split()
_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def _alias(ticker: str) -> tuple[str, str]:
    """A ticker's search pattern and its JavaScript regex flags."""
    if ticker in ALIASES:
        return ALIASES[ticker], "i"
    return rf"\b{re.escape(ticker)}\b", "" if len(ticker) <= 2 else "i"


def _hours(rows: list[ChatMessage], tz: ZoneInfo) -> list[int]:
    by_hour = Counter(int(local_hm(r.date, tz)[:2]) for r in rows)
    return [by_hour[h] for h in range(24)]


def _dates(day: date) -> dict:
    return {
        "day": day.isoformat(),
        "short": f"{day.day} {_MONTHS[day.month - 1][:3]}",
        "label": f"{_WEEKDAYS[day.weekday()]} {day.day} de {_MONTHS[day.month - 1]} de {day.year}",
    }


def day_entry(day: date, summary: dict) -> dict:
    """One line of the list of every stored day: its dates, mood and headline."""
    return {**_dates(day), "animo": summary.get("animo", ""), "titular": summary.get("titular", "")}


def _tabs(summary: dict, topics: Topics, rows: dict[int, list[ChatMessage]], analysts: list[Person]) -> list[dict]:
    """Per tab: its analysts with their messages of the day, and the indexes of the actions and operations that come
    from its topics (by topic name or strategy, as the model copied them)."""
    posts = Counter(r.user_id for msgs in rows.values() for r in msgs)

    def tab(t: Tab) -> dict:
        mine = [x for x in topics.items if x.id in t.topics]
        names = {x.name.casefold() for x in mine}
        strategies = {x.strategy.casefold() for x in mine if x.strategy}
        people = [p for key in t.analysts for p in analysts if p.matches(key)]

        def mine_act(a: dict) -> bool:
            sources = {f.casefold() for f in a.get("fuentes", [])}
            return a.get("estrategia", "").casefold() in strategies or bool(names & sources)

        return {
            "name": t.name,
            "analysts": [{"id": p.id, "name": p.name, "n": posts[p.id]} for p in dict.fromkeys(people)],
            "acts": [i for i, a in enumerate(summary.get("acciones") or []) if mine_act(a)],
            "ops": [i for i, o in enumerate(summary["operaciones"]) if o.get("tema", "").casefold() in names],
        }

    return [tab(t) for t in topics.tabs]


def day_report(
    day: date,
    summary: dict,
    topics: Topics,
    rows: dict[int, list[ChatMessage]],
    people: int,
    analysts: list[Person] = (),
) -> dict:
    """Summary, counts, top tickers and every message of the day, in the shape the page's script reads."""
    stamped, feed, comments = [], [], []
    for t in topics.items:
        (feed if t.posts else comments).extend(rows[t.id])
        for r in rows[t.id]:
            m = {"t": local_hm(r.date, topics.tz), "a": r.author, "x": r.text}
            if t.posts:
                m["j"] = 1
            if is_reply(r, t.id):
                m["r"] = r.reply_author
            stamped.append((r.date, m))
    # by the stored UTC time, not "HH:MM": the night after midnight comes last
    msgs = [m for _, m in sorted(stamped, key=lambda x: x[0])]

    seen = Counter(c.lstrip("$").upper() for m in msgs for c in set(CAPS.findall(m["x"])))
    candidates = {o["ticker"] for o in summary["operaciones"]} | set(ALIASES)
    candidates |= {t for t, n in seen.items() if n >= 5 and t not in _NOT_TICKERS_REPORT}
    alias = {t: _alias(t) for t in sorted(candidates)}  # ties in `most_common` keep name order
    counts = {t: sum(bool(re.search(p, m["x"], re.I if f else 0)) for m in msgs) for t, (p, f) in alias.items()}
    ticks = [[t, n] for t, n in Counter(counts).most_common(TOP_TICKERS) if n]
    shown = {t for t, _ in ticks} | {o["ticker"] for o in summary["operaciones"]}
    return {
        **_dates(day),
        "s": summary,
        "k": {"feed": len(feed), "comments": len(comments), "people": people},
        "h0": topics.day_start.hour,  # the hour the day's charts start at
        "com": _hours(comments, topics.tz),
        "feed": _hours(feed, topics.tz),
        "ticks": ticks,
        "alias": {t: alias[t] for t in sorted(shown) if counts.get(t)},
        "msgs": msgs,
        "tabs": _tabs(summary, topics, rows, list(analysts)),
    }
