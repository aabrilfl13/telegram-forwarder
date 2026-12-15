"""Summarize one day of the feed topic and its comment topic with Claude.

Usage:
    uv run python app/summarize.py --day 2026-12-14 --dry-run   # digest only, no API call
    uv run python app/summarize.py --day 2026-12-14             # summarize, store in `analyses`, write the report
    uv run python app/summarize.py --report                      # only rewrite the HTML report of the last days
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import urllib.request
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from shared.database import DEFAULT_URL as _DEFAULT_URL
from shared.database import analyses as _analyses
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

load_dotenv()

# telegram_topic_id of each topic (stable across DBs, unlike topics.id)
FEED_TOPIC = int(os.environ["SUMMARY_FEED_TOPIC"])  # the analyst's posts
COMMENTS_TOPIC = int(os.environ["SUMMARY_COMMENTS_TOPIC"])  # the members' comments
TZ = ZoneInfo(os.getenv("SUMMARY_TZ", "Europe/Madrid"))
PROVIDER = os.getenv("SUMMARY_PROVIDER", "claude")  # tried first; the other one is the fallback
CLAUDE_MODEL = os.getenv("SUMMARY_MODEL", "sonnet")  # a Claude Code alias or full model name
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-super-120b-a12b")
NVIDIA_BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")

REPORT_PATH = Path(os.getenv("REPORT_PATH", "app/data/reports/informe.html"))
TEMPLATE = Path(__file__).parent / "templates" / "report.html"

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


SYSTEM = """Eres un analista que resume un día de un grupo de Telegram de inversión en bolsa.
Recibes los mensajes del canal del analista (publica alertas de compra y venta)
y una selección de los comentarios de los miembros. Resume en español, sin inventar datos:
cita solo precios, niveles y tickers que aparezcan en los mensajes. Sé breve: quien lo lee
quiere entender el día de un vistazo."""

_SENTIMENT = {"type": "string", "enum": ["positivo", "negativo", "mixto", "neutral"]}
_STR = {"type": "string"}


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SCHEMA = _obj(
    animo={**_SENTIMENT, "description": "ánimo general del chat"},
    titular={"type": "string", "description": "la causa principal del ánimo, en minúscula, máx. 12 palabras"},
    entradilla={"type": "string", "description": "2-3 frases: qué hizo el analista y cómo reaccionó el chat"},
    operaciones={
        "type": "array",
        "description": "compras, ventas y opiniones del analista sobre valores concretos, en orden de hora",
        "items": _obj(
            hora={"type": "string", "description": "HH:MM"},
            ticker={"type": "string", "description": "ticker en mayúsculas, p. ej. ORCL"},
            accion={"type": "string", "enum": ["compra", "venta", "mantener", "opinion", "aviso"]},
            detalle={"type": "string", "description": "precio, nivel, stop, objetivo, motivo"},
            reaccion={"type": "string", "description": "cómo reaccionó el chat, una frase"},
        ),
    },
    temas={
        "type": "array",
        "description": "3-6 temas de conversación del chat",
        "items": _obj(tema=_STR, sentimiento=_SENTIMENT, resumen=_STR),
    },
    destacado={
        "description": "tabla de cifras del día si las hay (p. ej. resultados de una empresa), si no null",
        "anyOf": [
            {"type": "null"},
            _obj(
                titulo={"type": "string", "description": "la conclusión de las cifras"},
                filas={
                    "type": "array",
                    "items": _obj(dato=_STR, real=_STR, esperado=_STR, por_debajo={"type": "boolean"}),
                },
                fuente={"type": "string", "description": "de qué mensajes salen las cifras"},
            ),
        ],
    },
)


async def _claude(digest: str) -> tuple[dict, dict]:
    """Claude Code (`claude -p`), signed in with the Claude subscription.

    Auth: `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. An `ANTHROPIC_API_KEY`, if set, wins over it.
    """
    proc = await asyncio.create_subprocess_exec(
        "claude",
        "-p",
        "Resume el día de este digest.",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(SCHEMA),
        "--system-prompt",
        SYSTEM,
        "--model",
        CLAUDE_MODEL,
        "--tools",
        "",
        "--no-session-persistence",
        "--strict-mcp-config",  # no MCP servers from the user's settings
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(digest.encode()), timeout=600)
    try:
        out = json.loads(stdout)
    except json.JSONDecodeError:
        out = {}
    if proc.returncode or out.get("is_error") or "structured_output" not in out:  # e.g. declined or limit hit
        raise RuntimeError(f"claude -p failed ({proc.returncode}): {out.get('result') or stderr.decode()[-500:]}")
    usage = out.get("usage", {})
    meta = {
        "model": next(iter(out.get("modelUsage", {})), CLAUDE_MODEL),
        "input_tokens": usage.get("input_tokens", 0)
        + usage.get("cache_read_input_tokens", 0)
        + usage.get("cache_creation_input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
    }
    return out["structured_output"], meta


def _nvidia_request(digest: str) -> dict:
    body = {
        "model": NVIDIA_MODEL,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": digest}],
        "temperature": 0.2,
        "max_tokens": 8000,
        "response_format": {"type": "json_schema", "json_schema": {"name": "resumen", "schema": SCHEMA}},
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{NVIDIA_BASE_URL}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {os.environ['NVIDIA_API_KEY']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


async def _nvidia(digest: str) -> tuple[dict, dict]:
    """Nemotron on NVIDIA's API (free tier, `NVIDIA_API_KEY` from build.nvidia.com)."""
    out = await asyncio.to_thread(_nvidia_request, digest)
    content = re.sub(r"<think>.*?(</think>|$)", "", out["choices"][0]["message"]["content"] or "", flags=re.S)
    result = json.loads(content[content.find("{") : content.rfind("}") + 1])  # tolerate text around the JSON
    missing = set(SCHEMA["required"]) - set(result)
    if missing:
        raise RuntimeError(f"Nemotron answer misses {sorted(missing)}")
    usage = out.get("usage", {})
    meta = {
        "model": out.get("model", NVIDIA_MODEL),
        "input_tokens": usage.get("prompt_tokens", 0),
        "output_tokens": usage.get("completion_tokens", 0),
    }
    return result, meta


_PROVIDERS = {
    "claude": (_claude, lambda: shutil.which("claude")),
    "nvidia": (_nvidia, lambda: os.getenv("NVIDIA_API_KEY")),
}


async def summarize(digest: str) -> tuple[dict, dict]:
    """Summary and `{model, input_tokens, output_tokens}`, from `SUMMARY_PROVIDER` or else the other provider."""
    errors = []
    for name in sorted(_PROVIDERS, key=lambda n: n != PROVIDER):
        call, configured = _PROVIDERS[name]
        if not configured():
            errors.append(f"{name}: not configured")
            continue
        try:
            return await call(digest)
        except Exception as e:  # any failure moves on to the fallback
            errors.append(f"{name}: {e}")
    raise RuntimeError("No summary. " + "; ".join(errors))


async def store(engine, day: date, result: dict, meta: dict) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(_analyses.create, checkfirst=True)  # a DB copy may predate the table
        await conn.execute(
            text(
                """
                INSERT INTO analyses (topic_id, analysis_type, model, input_tokens, output_tokens, result_json)
                SELECT id, 'daily_summary', :model, :inp, :out, :result FROM topics WHERE telegram_topic_id = :topic
                """
            ),
            {
                "model": meta["model"],
                "inp": meta["input_tokens"],
                "out": meta["output_tokens"],
                "result": json.dumps({"day": day.isoformat(), **result}, ensure_ascii=False),
                "topic": COMMENTS_TOPIC,
            },
        )


def to_markdown(day: date, r: dict) -> str:
    out = [
        f"# {day.isoformat()}: ánimo {r['animo']}, {r['titular']}",
        "",
        r["entradilla"],
        "",
        "## Operaciones del analista",
    ]
    out += [
        f"- {o['hora']} **{o['ticker']}** {o['accion']}: {o['detalle']}. Chat: {o['reaccion']}"
        for o in r["operaciones"]
    ] or ["- Ninguna"]
    out += ["", "## Temas"] + [f"- **{t['tema']}** ({t['sentimiento']}): {t['resumen']}" for t in r["temas"]]
    if d := r["destacado"]:
        out += ["", f"## {d['titulo']}"]
        out += [f"- {f['dato']}: {f['real']} (esperado {f['esperado']})" for f in d["filas"]]
    return "\n".join(out)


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
_NOT_TICKERS_REPORT = _NOT_TICKERS | set("IA FED CEO EEUU USA USD EUR ETF IPC BPA PER CAPEX TP SL BE PDF IPO".split())
TOP_TICKERS = 8


def _alias(ticker: str) -> tuple[str, str]:
    if ticker in ALIASES:
        return ALIASES[ticker], "i"
    return rf"\b{re.escape(ticker)}\b", "" if len(ticker) <= 2 else "i"


async def day_data(engine, day: date, summary: dict) -> dict:
    """Everything the report page shows for one day: the stored summary plus counts and messages."""
    start, end = _utc_bounds(day)
    async with engine.connect() as conn:
        feed = await _fetch(conn, FEED_TOPIC, start, end)
        comments = await _fetch(conn, COMMENTS_TOPIC, start, end)
        people = await conn.scalar(
            text(
                "SELECT COUNT(DISTINCT m.user_id) FROM messages m JOIN topics t ON t.id = m.topic_id "
                "WHERE t.telegram_topic_id = :topic AND m.date >= :start AND m.date < :end"
            ),
            {"topic": COMMENTS_TOPIC, "start": start, "end": end},
        )
    msgs = []
    for topic, rows in ((FEED_TOPIC, feed), (COMMENTS_TOPIC, comments)):
        for r in rows:
            m = {"t": _local_hm(r.date), "a": r.author, "x": r.text}
            if topic == FEED_TOPIC:
                m["j"] = 1
            if r.reply_to_telegram_id != topic and r.reply_author:  # topic root is not a real reply
                m["r"] = r.reply_author
            msgs.append(m)
    msgs.sort(key=lambda m: m["t"])

    hours = lambda rows: [sum(int(_local_hm(r.date)[:2]) == h for r in rows) for h in range(24)]  # noqa: E731
    seen = Counter(c.lstrip("$").upper() for m in msgs for c in set(_CAPS.findall(m["x"])))
    candidates = {o["ticker"] for o in summary["operaciones"]} | set(ALIASES)
    candidates |= {t for t, n in seen.items() if n >= 5 and t not in _NOT_TICKERS_REPORT}
    alias = {t: _alias(t) for t in sorted(candidates)}  # ties in `most_common` keep name order
    counts = {t: sum(bool(re.search(p, m["x"], re.I if f else 0)) for m in msgs) for t, (p, f) in alias.items()}
    ticks = [[t, n] for t, n in Counter(counts).most_common(TOP_TICKERS) if n]
    shown = {t for t, _ in ticks} | {o["ticker"] for o in summary["operaciones"]}
    return {
        "day": day.isoformat(),
        "short": f"{day.day} {_MONTHS[day.month - 1][:3]}",
        "label": f"{_WEEKDAYS[day.weekday()]} {day.day} de {_MONTHS[day.month - 1]} de {day.year}",
        "s": summary,
        "k": {"feed": len(feed), "comments": len(comments), "people": people},
        "com": hours(comments),
        "feed": hours(feed),
        "ticks": ticks,
        "alias": {t: alias[t] for t in sorted(shown) if counts.get(t)},
        "msgs": msgs,
    }


_WEEKDAYS = "lunes martes miércoles jueves viernes sábado domingo".split()
_MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


async def render_report(engine, days: int) -> str | None:
    """The last `days` stored summaries, newest first, as one HTML page with a day switcher; None if none."""
    async with engine.connect() as conn:
        await conn.run_sync(_analyses.create, checkfirst=True)
        rows = (
            await conn.execute(
                text("SELECT result_json FROM analyses WHERE analysis_type = 'daily_summary' ORDER BY id")
            )
        ).all()
    latest = {}  # day -> newest summary of that day
    for (raw,) in rows:
        r = json.loads(raw)
        latest[r.pop("day")] = r
    picked = sorted(latest, reverse=True)[:days]
    if not picked:
        return None
    data = {"days": [await day_data(engine, date.fromisoformat(d), latest[d]) for d in picked]}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")  # keep the <script> block closed
    return TEMPLATE.read_text().replace("/*DATA*/", payload)


async def write_report(engine, days: int) -> Path:
    html = await render_report(engine, days)
    if html is None:
        raise SystemExit("No stored daily summaries yet")
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(html)
    return REPORT_PATH


async def summarize_day(engine, day: date, save: bool = True) -> tuple[dict, dict]:
    """Build the day's digest, summarize it and, if `save`, store it in `analyses`."""
    digest, stats = await build_digest(engine, day)
    if not stats["feed_msgs"] and not stats["comment_msgs"]:
        raise SystemExit(f"No messages on {day}")
    result, meta = await summarize(digest)
    if save:
        await store(engine, day, result, meta)
    return result, meta


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--day", type=date.fromisoformat, default=datetime.now(TZ).date() - timedelta(days=1))
    p.add_argument("--dry-run", action="store_true", help="print the digest and its size, call no API")
    p.add_argument("--no-store", action="store_true", help="do not save the result in `analyses`")
    p.add_argument("--report", action="store_true", help="only rewrite the HTML report from stored summaries")
    p.add_argument("--days", type=int, default=7, help="days in the HTML report (default 7)")
    args = p.parse_args()

    engine = create_async_engine(os.getenv("DATABASE_URL") or _DEFAULT_URL)
    try:
        if args.report:
            print(await write_report(engine, args.days))
            return
        if args.dry_run:
            digest, stats = await build_digest(engine, args.day)
            print(digest)
            print(f"-- {stats}, {len(digest)} chars")
            return
        result, meta = await summarize_day(engine, args.day, save=not args.no_store)
        print(to_markdown(args.day, result))
        print(f"\n-- {meta['model']}: {meta['input_tokens']} input / {meta['output_tokens']} output tokens")
        if not args.no_store:
            print(await write_report(engine, args.days))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
