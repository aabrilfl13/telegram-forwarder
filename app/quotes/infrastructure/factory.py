import os
from functools import cache

from quotes.application.services import Quotes
from quotes.infrastructure.twelve_data import TwelveData


@cache
def quotes() -> Quotes:
    """One service per process, so its cache is shared by every request."""
    # 300 s matches the 5-minute bars and keeps the free plan within its 800 calls a day.
    return Quotes(TwelveData(os.getenv("TWELVE_DATA_API_KEY", "")), ttl=float(os.getenv("QUOTES_TTL", "300")))
