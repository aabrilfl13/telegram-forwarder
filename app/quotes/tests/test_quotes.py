import asyncio

import pytest

from quotes.application.ports import QuoteSource
from quotes.application.services import Quotes
from quotes.domain.entities import Currency, Series
from quotes.domain.errors import UnknownTicker
from quotes.infrastructure.yahoo import parse_chart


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


def test_parse_chart_uses_exchange_time_and_skips_empty_bars():
    result = {
        "meta": {"currency": "USD", "exchangeTimezoneName": "America/New_York", "chartPreviousClose": 175.0},
        "timestamp": [1797258600, 1797258900, 1797259200],  # 2026-12-14 09:30, 09:35, 09:40 New York
        "indicators": {"quote": [{"close": [180.0, None, 181.5]}]},
    }
    s = parse_chart("ORCL", result)
    assert s.points == [("2026-12-14 09:30:00", 180.0), ("2026-12-14 09:40:00", 181.5)]
    assert (s.currency, s.previous_close) == ("USD", 175.0)
    with pytest.raises(UnknownTicker):
        parse_chart("XXXX", {"meta": {}, "timestamp": [], "indicators": {"quote": [{"close": []}]}})
