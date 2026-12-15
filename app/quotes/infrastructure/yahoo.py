import asyncio
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from quotes.application.ports import QuoteSource
from quotes.domain.entities import Series
from quotes.domain.errors import SourceUnavailable, UnknownTicker

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
# Yahoo answers 429 to clients without a browser-like User-Agent.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
}


class YahooFinance(QuoteSource):
    """Yahoo Finance's chart endpoint. Not a public API: no key, but it can change or block without notice."""

    def __init__(self, interval: str = "5m") -> None:
        self.interval = interval

    def _chart(self, symbol: str, **params: str) -> dict:
        url = CHART_URL + urllib.parse.quote(symbol) + "?" + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=15) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise UnknownTicker(symbol) from e
            raise SourceUnavailable(f"HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise SourceUnavailable(str(e)) from e
        chart = body.get("chart") or {}
        if chart.get("error") or not chart.get("result"):
            raise UnknownTicker(symbol)
        return chart["result"][0]

    async def intraday(self, ticker: str) -> Series:
        result = await asyncio.to_thread(self._chart, ticker, range="1d", interval=self.interval)
        return parse_chart(ticker, result)

    async def rate(self, base: str, quote: str) -> float:
        result = await asyncio.to_thread(self._chart, f"{base}{quote}=X", range="1d", interval="1d")
        return float(result["meta"]["regularMarketPrice"])


def parse_chart(ticker: str, result: dict) -> Series:
    """A chart result as a `Series` in the exchange's local time, skipping bars without a close."""
    meta = result.get("meta", {})
    tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
    closes = ((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    points = [
        (datetime.fromtimestamp(ts, tz).strftime("%Y-%m-%d %H:%M:%S"), float(c))
        for ts, c in zip(result.get("timestamp") or [], closes)
        if c is not None
    ]
    if not points:
        raise UnknownTicker(ticker)
    return Series(ticker, meta.get("currency") or "USD", points, meta.get("chartPreviousClose"))
