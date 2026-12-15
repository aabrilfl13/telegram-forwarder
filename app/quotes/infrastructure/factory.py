import os
from functools import cache

from quotes.application.services import Quotes
from quotes.infrastructure.twelve_data import TwelveData


@cache
def quotes() -> Quotes:
    """One service per process, so its cache is shared by every request."""
    # An hour keeps a report with many tickers within the free plan's 800 calls a day.
    return Quotes(TwelveData(os.getenv("TWELVE_DATA_API_KEY", "")), ttl=float(os.getenv("QUOTES_TTL", "3600")))
