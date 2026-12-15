import os
from functools import cache

from redis import Redis

from quotes.application.services import Quotes
from quotes.infrastructure.redis_cache import RedisCache
from quotes.infrastructure.twelve_data import TwelveData


@cache
def quotes() -> Quotes:
    """One service per process; the cache is in Redis, shared by every process."""
    # An hour keeps a report with many tickers within the free plan's 800 calls a day.
    return Quotes(
        TwelveData(os.getenv("TWELVE_DATA_API_KEY", "")),
        ttl=float(os.getenv("QUOTES_TTL", "3600")),
        cache=RedisCache(Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"))),
    )
