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
