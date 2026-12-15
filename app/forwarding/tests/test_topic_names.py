import asyncio

from shared.database import metadata
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from forwarding.infrastructure.archive import save_message


def msg(id: int, title: str | None) -> dict:
    """A message as the Redis queue hands it over."""
    m = {
        "id": id,
        "chat": {"id": -100},
        "message_thread_id": 10,
        "from_user": None,
        "reply_to_message_id": None,
        "date": "2026-12-15",
    }
    return {**m, "topic": {"id": 10, "title": title}} if title else m


def test_each_new_message_stores_its_topic_title():
    async def run():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        names = []
        for i, title in enumerate(["Old", None, "New"]):  # a message without topic keeps the last title
            await save_message(engine, msg(i, title))
            async with engine.connect() as conn:
                names.append(await conn.scalar(text("SELECT name FROM topics WHERE telegram_topic_id = 10")))
        await engine.dispose()
        return names

    assert asyncio.run(run()) == ["Old", "Old", "New"]
