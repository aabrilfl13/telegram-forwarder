import os
from functools import cache

from quotes.application.services import Quotes
from quotes.infrastructure.yahoo import YahooFinance


@cache
def quotes() -> Quotes:
    """One service per process, so its cache is shared by every request."""
    return Quotes(YahooFinance(), ttl=float(os.getenv("QUOTES_TTL", "60")))
