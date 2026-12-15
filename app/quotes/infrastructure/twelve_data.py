import asyncio
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from quotes.application.ports import QuoteSource
from quotes.domain.entities import Series
from quotes.domain.errors import SourceUnavailable, UnknownTicker

API_URL = "https://api.twelvedata.com/"


class TwelveData(QuoteSource):
    """Twelve Data's REST API. The free plan allows 8 calls a minute and 800 a day; each call here costs one."""

    def __init__(self, api_key: str, interval: str = "5min", sleep=time.sleep) -> None:
        self.api_key = api_key
        self.interval = interval
        self.sleep = sleep

    def _get(self, endpoint: str, symbol: str, **params: str) -> dict:
        try:
            return self._get_once(endpoint, symbol, **params)
        except SourceUnavailable as e:
            if "current minute" not in str(e):
                raise
        # Out of this minute's credits: the report asks for many tickers at once, so wait for the next minute.
        self.sleep(61 - time.time() % 60)
        return self._get_once(endpoint, symbol, **params)

    def _get_once(self, endpoint: str, symbol: str, **params: str) -> dict:
        query = urllib.parse.urlencode({"symbol": symbol, "apikey": self.api_key, **params})
        try:
            with urllib.request.urlopen(API_URL + endpoint + "?" + query, timeout=6) as r:
                body = json.load(r)
        except urllib.error.HTTPError as e:
            body = _error_body(e)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            raise SourceUnavailable(str(e)) from e
        if body.get("status") == "error":
            code, message = body.get("code"), body.get("message", "")
            if code in (400, 404):  # unknown symbol: the docs do not say which of the two it is
                raise UnknownTicker(symbol)
            raise SourceUnavailable(f"HTTP {code}: {message}")
        return body

    async def intraday(self, ticker: str) -> Series:
        # A US session has 78 five-minute bars; 100 covers it, and only the last day is kept.
        body = await asyncio.to_thread(
            self._get, "time_series", ticker, interval=self.interval, outputsize="100", order="asc"
        )
        return parse_time_series(ticker, body)

    async def rate(self, base: str, quote: str) -> float:
        body = await asyncio.to_thread(self._get, "exchange_rate", f"{base}/{quote}")
        return float(body["rate"])


def _error_body(e: urllib.error.HTTPError) -> dict:
    try:
        return json.load(e)
    except (json.JSONDecodeError, ValueError):
        return {"status": "error", "code": e.code}


def parse_time_series(ticker: str, body: dict) -> Series:
    """The last trading day of a `time_series` answer, oldest first, in the exchange's local time."""
    values = body.get("values") or []
    if not values:
        raise UnknownTicker(ticker)
    last_day = values[-1]["datetime"][:10]
    points = [(v["datetime"], float(v["close"])) for v in values if v["datetime"].startswith(last_day)]
    return Series(ticker, (body.get("meta") or {}).get("currency") or "USD", points)
