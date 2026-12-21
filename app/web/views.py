import asyncio
import logging
import re
from datetime import date

from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from quotes.domain.entities import Currency
from quotes.domain.errors import SourceUnavailable, UnknownTicker
from quotes.infrastructure.factory import quotes
from shared.avatars import avatar_path
from summaries.infrastructure.factory import daily_summaries
from summaries.infrastructure.report_page import render_page

_TICKER = re.compile(r"[A-Z0-9.]{1,10}")
log = logging.getLogger(__name__)


async def _report(days: int, pick: date | None) -> dict | None:
    async with daily_summaries() as service:
        return await service.report(days, pick)


def report(request: HttpRequest) -> HttpResponse:
    """The last `?dias=` days (default 3, at most 60), plus the day in `?dia=YYYY-MM-DD` if it has a summary."""
    dias = request.GET.get("dias", "")
    days = min(int(dias), 60) if dias.isdigit() and int(dias) else 3
    try:
        pick = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        pick = None
    data = asyncio.run(_report(days, pick))
    if data is None:
        return HttpResponse("Todavía no hay resúmenes diarios guardados.", content_type="text/plain; charset=utf-8")
    for day in data["days"]:
        for tab in day["tabs"]:
            for a in tab["analysts"]:
                a["photo"] = avatar_path(a["id"]).exists()
    return HttpResponse(render_page(data))


def avatar(request: HttpRequest, user_id: int) -> FileResponse:
    """The profile photo the listener saved for `user_id`."""
    path = avatar_path(user_id)
    if not path.exists():
        raise Http404("Sin foto.")
    response = FileResponse(path.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "max-age=86400"
    return response


def prices(request: HttpRequest, ticker: str) -> JsonResponse:
    """The latest session of `ticker` in `?moneda=EUR|USD` (default EUR), for the report's charts."""
    ticker = ticker.upper()
    if not _TICKER.fullmatch(ticker):
        return JsonResponse({"error": "Ticker no válido."}, status=400)
    try:
        currency = Currency(request.GET.get("moneda", "EUR").upper())
    except ValueError:
        return JsonResponse({"error": "Moneda no válida: usa EUR o USD."}, status=400)
    try:
        s = asyncio.run(quotes().chart(ticker, currency))
    except UnknownTicker:
        return JsonResponse({"error": f"No hay cotización para {ticker}."}, status=404)
    except SourceUnavailable as e:
        log.warning("Quotes for %s failed: %s", ticker, e)
        return JsonResponse({"error": "La fuente de cotizaciones no responde. Prueba en un minuto."}, status=502)
    return JsonResponse(
        {
            "ticker": s.ticker,
            "currency": s.currency,
            "points": s.points,
            "previous_close": s.previous_close,
            "last": s.last,
            "change_pct": round(s.change_pct, 2),
        }
    )
