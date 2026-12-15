import asyncio

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from summaries.infrastructure.factory import daily_summaries
from summaries.infrastructure.report_page import render_page


async def _report(days: int) -> dict | None:
    async with daily_summaries() as service:
        return await service.report(days)


@login_required
def report(request: HttpRequest) -> HttpResponse:
    dias = request.GET.get("dias", "")
    days = min(int(dias), 60) if dias.isdigit() and int(dias) else 7
    data = asyncio.run(_report(days))
    if data is None:
        return HttpResponse("Todavía no hay resúmenes diarios guardados.", content_type="text/plain; charset=utf-8")
    return HttpResponse(render_page(data))
