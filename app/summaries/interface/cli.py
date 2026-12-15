"""Summarize one day of the feed topic and its comment topic.

Usage (from `app/`):
    python -m summaries.interface.cli --day 2026-12-14 --dry-run   # digest only, no model call
    python -m summaries.interface.cli --day 2026-12-14             # summarize, store in `analyses`, write the report
    python -m summaries.interface.cli --report                     # only rewrite the HTML report of the last days
"""

import argparse
import asyncio
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from summaries.application.services import DailySummaries
from summaries.infrastructure.factory import daily_summaries, topics_from_env
from summaries.infrastructure.report_page import render_page

REPORT_PATH = Path(os.getenv("REPORT_PATH", "data/reports/informe.html"))  # relative to `app/`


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
    out += ["", "## Cómo actuar"]
    out += [
        f"- [{a['estrategia']}] **{a['ticker']}** {a['accion']} {a['niveles']}: {a['motivo']} "
        f"({', '.join(a['fuentes'])}; consenso {a['consenso']})"
        for a in r.get("acciones", [])
    ] or ["- Nada claro"]
    out += [f"- Conexión ({', '.join(c['temas'])}): {c['resumen']}" for c in r.get("conexiones", [])]
    out += ["", "## Temas"] + [f"- **{t['tema']}** ({t['sentimiento']}): {t['resumen']}" for t in r["temas"]]
    if d := r["destacado"]:
        out += ["", f"## {d['titulo']}"]
        out += [f"- {f['dato']}: {f['real']} (esperado {f['esperado']})" for f in d["filas"]]
    return "\n".join(out)


async def write_report(service: DailySummaries, days: int) -> Path:
    data = await service.report(days)
    if data is None:
        raise SystemExit("No stored daily summaries yet")
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(render_page(data))
    return REPORT_PATH


async def main() -> None:
    yesterday = datetime.now(topics_from_env().tz).date() - timedelta(days=1)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--day", type=date.fromisoformat, default=yesterday)
    p.add_argument("--dry-run", action="store_true", help="print the digest and its size, call no model")
    p.add_argument("--no-store", action="store_true", help="do not save the result in `analyses`")
    p.add_argument("--report", action="store_true", help="only rewrite the HTML report from stored summaries")
    p.add_argument("--days", type=int, default=7, help="days in the HTML report (default 7)")
    args = p.parse_args()

    async with daily_summaries() as service:
        if args.report:
            print(await write_report(service, args.days))
            return
        if args.dry_run:
            digest, stats = await service.digest(args.day)
            print(digest)
            print(f"-- {stats}, {len(digest)} chars")
            return
        summary, usage = await service.summarize_day(args.day, save=not args.no_store)
        print(to_markdown(args.day, summary))
        print(f"\n-- {usage.model}: {usage.input_tokens} input / {usage.output_tokens} output tokens")
        if not args.no_store:
            print(await write_report(service, args.days))


if __name__ == "__main__":
    asyncio.run(main())
