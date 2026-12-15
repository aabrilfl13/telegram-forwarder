import json

import redis.asyncio as aioredis
from shared.log import setup_logging

from forwarding.application.ports import SaveQueue
from forwarding.domain.entities import IncomingMessage

QUEUE_KEY = "telegram:save_queue"

logger = setup_logging("save_queue")


async def connect_redis(url: str) -> aioredis.Redis:
    return aioredis.from_url(url, decode_responses=True)


class RedisSaveQueue(SaveQueue):
    """A Redis list of `{"msg": <message JSON>, "dest_telegram_id": ...}`; survives a restart of the listener."""

    def __init__(self, redis: aioredis.Redis) -> None:
        self.redis = redis

    async def push(self, message: IncomingMessage, dest_telegram_id: int | None) -> None:
        try:
            payload = json.dumps({"msg": str(message.raw), "dest_telegram_id": dest_telegram_id})
            await self.redis.rpush(QUEUE_KEY, payload)
        except Exception as exc:
            logger.error(f"Redis enqueue failed for message {message.id}: {exc}")

    async def pop(self, timeout: float) -> tuple[object, int | None] | None:
        result = await self.redis.blpop(QUEUE_KEY, timeout=timeout)
        if result is None:
            return None
        data = json.loads(result[1])
        if isinstance(data, dict) and "msg" in data:
            msg = json.loads(data["msg"]) if isinstance(data["msg"], str) else data["msg"]
            return msg, data.get("dest_telegram_id")
        return data, None  # payloads queued before `dest_telegram_id` existed

    async def pending(self) -> int:
        return await self.redis.llen(QUEUE_KEY)
