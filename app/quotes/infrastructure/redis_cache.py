from redis import Redis

from quotes.application.ports import PriceCache

# Expired prices stay a week, to show while the source fails; then Redis drops them.
KEEP_SECONDS = 7 * 24 * 3600


class RedisCache(PriceCache):
    """Prices in Redis, so every web process and restart shares them."""

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    def get(self, key: str) -> str | None:
        value = self.redis.get(key)
        return value.decode() if value else None

    def set(self, key: str, value: str) -> None:
        self.redis.set(key, value, ex=KEEP_SECONDS)
