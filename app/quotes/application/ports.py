from abc import ABC, abstractmethod

from quotes.domain.entities import Series


class QuoteSource(ABC):
    """Where prices and exchange rates come from. Raises `UnknownTicker` or `SourceUnavailable`."""

    @abstractmethod
    async def intraday(self, ticker: str) -> Series:
        """The latest session of `ticker` in the currency it trades in."""

    @abstractmethod
    async def rate(self, base: str, quote: str) -> float:
        """How many `quote` one `base` buys now, e.g. rate("USD", "EUR") = 0.92."""


class PriceCache(ABC):
    """Where loaded prices are kept as text, shared by every process that reads them."""

    @abstractmethod
    def get(self, key: str) -> str | None: ...

    @abstractmethod
    def set(self, key: str, value: str) -> None: ...


class MemoryCache(PriceCache):
    """A cache for one process, for tests and runs without Redis."""

    def __init__(self) -> None:
        self._items: dict[str, str] = {}

    def get(self, key: str) -> str | None:
        return self._items.get(key)

    def set(self, key: str, value: str) -> None:
        self._items[key] = value
