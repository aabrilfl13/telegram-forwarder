import dataclasses
import json
import time
from collections.abc import Awaitable, Callable

from quotes.application.ports import MemoryCache, PriceCache, QuoteSource
from quotes.domain.entities import Currency, Series
from quotes.domain.errors import SourceUnavailable


class Quotes:
    """Charts of tickers in the chosen currency, cached for `ttl` seconds to stay within the source's limits."""

    def __init__(
        self,
        source: QuoteSource,
        ttl: float = 60,
        clock: Callable[[], float] = time.time,
        cache: PriceCache | None = None,
    ) -> None:
        self.source = source
        self.ttl = ttl
        self.clock = clock
        self.cache = cache or MemoryCache()

    async def _cached(self, key: str, load: Callable[[], Awaitable[object]]) -> object:
        """`load()`'s value, or the cached one while it is fresh. Values must be JSON."""
        raw = self.cache.get(key)
        hit = json.loads(raw) if raw else None
        if hit and hit["until"] > self.clock():
            return hit["value"]
        try:
            value = await load()
        except SourceUnavailable:
            if hit:  # an old price beats an error while the source is down or out of credits
                return hit["value"]
            raise
        self.cache.set(key, json.dumps({"until": self.clock() + self.ttl, "value": value}))
        return value

    async def _series(self, ticker: str) -> Series:
        async def load() -> dict:
            return dataclasses.asdict(await self.source.intraday(ticker))

        data = await self._cached(f"quotes:series:{ticker}", load)
        return Series(**{**data, "points": [tuple(p) for p in data["points"]]})

    async def chart(self, ticker: str, currency: Currency) -> Series:
        series = await self._series(ticker)
        if series.currency == currency.value:
            return series
        # shortcut: converts every point at the current rate, not the rate of its time; fine for one session
        rate = await self._cached(
            f"quotes:rate:{series.currency}:{currency.value}",
            lambda: self.source.rate(series.currency, currency.value),
        )
        return series.converted(rate, currency)
