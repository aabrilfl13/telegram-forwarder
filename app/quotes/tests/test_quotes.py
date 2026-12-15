import asyncio
import io
import json
import urllib.request

import pytest

from quotes.application.ports import MemoryCache, QuoteSource
from quotes.application.services import Quotes
from quotes.domain.entities import Currency, Series
from quotes.domain.errors import SourceUnavailable, UnknownTicker
from quotes.infrastructure.twelve_data import TwelveData, parse_time_series


class FakeSource(QuoteSource):
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def intraday(self, ticker: str) -> Series:
        self.calls.append(ticker)
        return Series(ticker, "USD", [("2026-12-14 09:30:00", 100.0), ("2026-12-14 16:00:00", 110.0)])

    async def rate(self, base: str, quote: str) -> float:
        self.calls.append(f"{base}/{quote}")
        return 0.9


def test_series_change_and_conversion():
    s = Series("ORCL", "USD", [("a", 100.0), ("b", 110.0)])
    assert (s.last, round(s.change_pct, 2)) == (110.0, 10.0)
    eur = s.converted(0.9, Currency.EUR)
    assert (eur.currency, eur.points, round(eur.change_pct, 2)) == ("EUR", [("a", 90.0), ("b", 99.0)], 10.0)


def test_chart_converts_and_caches_until_ttl():
    now = [0.0]
    source = FakeSource()
    service = Quotes(source, ttl=60, clock=lambda: now[0])
    assert asyncio.run(service.chart("ORCL", Currency.EUR)).last == 99.0
    assert asyncio.run(service.chart("ORCL", Currency.USD)).last == 110.0
    assert source.calls == ["ORCL", "USD/EUR"]  # second call served from cache
    now[0] = 61
    asyncio.run(service.chart("ORCL", Currency.EUR))
    assert source.calls == ["ORCL", "USD/EUR", "ORCL", "USD/EUR"]


def test_change_is_from_previous_close_when_known():
    s = Series("ORCL", "USD", [("a", 100.0), ("b", 110.0)], previous_close=88.0)
    assert round(s.change_pct, 2) == 25.0
    assert s.converted(0.5, Currency.EUR).previous_close == 44.0


def test_parse_time_series_keeps_only_the_last_day():
    body = {
        "meta": {"symbol": "ORCL", "currency": "USD", "exchange_timezone": "America/New_York"},
        "values": [
            {"datetime": "2026-12-11 15:55:00", "close": "170.0"},
            {"datetime": "2026-12-14 09:30:00", "close": "180.0"},
            {"datetime": "2026-12-14 09:35:00", "close": "181.5"},
        ],
        "status": "ok",
    }
    s = parse_time_series("ORCL", body)
    assert s.points == [("2026-12-14 09:30:00", 180.0), ("2026-12-14 09:35:00", 181.5)]
    assert (s.currency, s.previous_close) == ("USD", None)
    with pytest.raises(UnknownTicker):
        parse_time_series("XXXX", {"meta": {}, "values": [], "status": "ok"})


def test_twelve_data_errors_map_to_domain_errors(monkeypatch):
    def answer(body):
        monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(body).encode()))

    source = TwelveData("key")
    answer({"code": 404, "message": "not found", "status": "error"})
    with pytest.raises(UnknownTicker):
        asyncio.run(source.intraday("XXXX"))
    answer({"code": 429, "message": "run out of credits", "status": "error"})
    with pytest.raises(SourceUnavailable, match="HTTP 429"):
        asyncio.run(source.intraday("ORCL"))
    answer({"symbol": "USD/EUR", "rate": 0.92, "timestamp": 1797258600})
    assert asyncio.run(source.rate("USD", "EUR")) == 0.92


def test_chart_serves_the_expired_price_when_the_source_fails():
    now = [0.0]
    source = FakeSource()
    service = Quotes(source, ttl=60, clock=lambda: now[0])
    assert asyncio.run(service.chart("ORCL", Currency.USD)).last == 110.0

    async def down(ticker: str) -> Series:
        raise SourceUnavailable("HTTP 429")

    source.intraday = down
    now[0] = 61
    assert asyncio.run(service.chart("ORCL", Currency.USD)).last == 110.0
    with pytest.raises(SourceUnavailable):
        asyncio.run(service.chart("MU", Currency.USD))


def test_twelve_data_waits_for_the_next_minute_once(monkeypatch):
    answers = [
        {"code": 429, "message": "You have run out of API credits for the current minute.", "status": "error"},
        {"symbol": "USD/EUR", "rate": 0.92, "timestamp": 1797258600},
    ]
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: io.BytesIO(json.dumps(answers.pop(0)).encode()))
    waits = []
    assert asyncio.run(TwelveData("key", sleep=waits.append).rate("USD", "EUR")) == 0.92
    assert len(waits) == 1 and 1 <= waits[0] <= 61


def test_a_second_service_reads_the_first_ones_cache():
    cache = MemoryCache()
    first, second = FakeSource(), FakeSource()
    asyncio.run(Quotes(first, ttl=60, cache=cache).chart("ORCL", Currency.EUR))
    s = asyncio.run(Quotes(second, ttl=60, cache=cache).chart("ORCL", Currency.EUR))
    assert (s.last, s.points[0], second.calls) == (99.0, ("2026-12-14 09:30:00", 90.0), [])
