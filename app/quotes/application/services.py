import time
from collections.abc import Awaitable, Callable

from quotes.application.ports import QuoteSource
from quotes.domain.entities import Currency, Series
from quotes.domain.errors import SourceUnavailable


class Quotes:
    """Charts of tickers in the chosen currency, cached for `ttl` seconds to stay within the source's limits."""

    def __init__(self, source: QuoteSource, ttl: float = 60, clock: Callable[[], float] = time.monotonic) -> None:
        self.source = source
        self.ttl = ttl
        self.clock = clock
        self._cache: dict[tuple, tuple[float, object]] = {}

    async def _cached(self, key: tuple, load: Callable[[], Awaitable[object]]) -> object:
        hit = self._cache.get(key)
        if hit and hit[0] > self.clock():
            return hit[1]
        try:
            value = await load()
        except SourceUnavailable:
            if hit:  # an old price beats an error while the source is down or out of credits
                return hit[1]
            raise
        self._cache[key] = (self.clock() + self.ttl, value)
        return value

    async def chart(self, ticker: str, currency: Currency) -> Series:
        series = await self._cached(("series", ticker), lambda: self.source.intraday(ticker))
        if series.currency == currency.value:
            return series
        # shortcut: converts every point at the current rate, not the rate of its time; fine for one session
        rate = await self._cached(
            ("rate", series.currency, currency.value), lambda: self.source.rate(series.currency, currency.value)
        )
        return series.converted(rate, currency)
