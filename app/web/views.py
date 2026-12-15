import asyncio
import os

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from shared.database import DEFAULT_URL as _DEFAULT_URL
from sqlalchemy.ext.asyncio import create_async_engine
from summarize import render_report


async def _render(days: int) -> str | None:
    engine = create_async_engine(os.getenv("DATABASE_URL") or _DEFAULT_URL)
    try:
        return await render_report(engine, days)
    finally:
        await engine.dispose()


@login_required
def report(request):
    dias = request.GET.get("dias", "")
    days = min(int(dias), 60) if dias.isdigit() and int(dias) else 7
    html = asyncio.run(_render(days))
    if html is None:
        return HttpResponse("Todavía no hay resúmenes diarios guardados.", content_type="text/plain; charset=utf-8")
    return HttpResponse(html)
