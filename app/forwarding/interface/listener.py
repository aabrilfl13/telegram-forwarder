"""Mirror new source messages into the destination chat and archive them.

Run: `python -m forwarding.interface.listener`
"""

import asyncio

from pyrogram import Client, filters
from pyrogram.handlers import MessageHandler
from pyrogram.types import Message
from shared.database import init_db
from shared.log import setup_logging

from forwarding.application.services import ForwardService, run_archive_worker
from forwarding.infrastructure.archive import SqlAlchemyArchive
from forwarding.infrastructure.avatars import AvatarSaver
from forwarding.infrastructure.config import SESSION_NAME, Settings
from forwarding.infrastructure.redis_queue import RedisSaveQueue, connect_redis
from forwarding.infrastructure.routes_file import JsoncRouteFile
from forwarding.infrastructure.telegram import PyrogramTelegram, to_incoming

logger = setup_logging("listener")


async def main() -> None:
    settings = Settings.from_env()
    routes = JsoncRouteFile()
    logger.info(f"Loaded {len(routes.all())} thread mappings")
    if settings.dry_run_forward:
        logger.warning("DRY_RUN_FORWARD enabled — messages will NOT be forwarded")
    if settings.dry_run_db:
        logger.warning("DRY_RUN_DB enabled — messages will NOT be saved to DB or Redis")

    engine = await init_db()
    redis = await connect_redis(settings.redis_url)
    queue = RedisSaveQueue(redis)
    archive = SqlAlchemyArchive(engine)

    pending = await queue.pending()
    if pending:
        logger.warning(f"Found {pending} unsaved messages in Redis from previous run — replaying now")
    stop = asyncio.Event()
    worker = asyncio.create_task(run_archive_worker(queue, archive, stop))

    client = Client(
        SESSION_NAME, api_id=settings.api_id, api_hash=settings.api_hash, session_string=settings.session_string
    )
    service = ForwardService(
        routes,
        PyrogramTelegram(client, settings.source_chat_id, settings.dest_chat_id),
        archive,
        queue,
        settings.source_chat_id,
        dry_run_forward=settings.dry_run_forward,
        dry_run_db=settings.dry_run_db,
    )

    avatars = AvatarSaver(client)

    async def on_message(_: Client, message: Message) -> None:
        await service.handle(to_incoming(message))
        await avatars.save(message.from_user)  # after forwarding, so a slow download never delays it

    client.add_handler(MessageHandler(on_message, filters.chat(settings.source_chat_id) & ~filters.service))
    try:
        async with client:
            logger.info(
                f"Listener starting — source chat {settings.source_chat_id} → dest chat {settings.dest_chat_id}"
            )
            await asyncio.Event().wait()
    finally:
        stop.set()
        await worker
        await redis.aclose()
        await engine.dispose()
        logger.info("Shutdown complete")


if __name__ == "__main__":
    asyncio.run(main())
