"""Backfill destination threads with the last messages of their source threads.

Run: `python -m forwarding.interface.populate [--debug] [--no-forward] [--no-db] [--no-redis]`
"""

import argparse
import asyncio
from pathlib import Path

from pyrogram import Client
from shared.database import init_db
from shared.log import setup_logging

from forwarding.application.services import PopulateService, drain_and_stop, run_archive_worker
from forwarding.domain.entities import IncomingMessage
from forwarding.infrastructure.archive import SqlAlchemyArchive
from forwarding.infrastructure.config import SESSION_NAME, Settings
from forwarding.infrastructure.redis_queue import RedisSaveQueue, connect_redis
from forwarding.infrastructure.routes_file import JsoncRouteFile
from forwarding.infrastructure.telegram import PyrogramTelegram

logger = setup_logging("populate")

MESSAGES_PER_THREAD = 10
SLEEP_BETWEEN_FORWARDS = 0.75  # seconds
DEBUG_DUMP_PATH = Path(__file__).parent.parent.parent / "data" / "messages_debug.log"


async def main(debug: bool = False, no_forward: bool = False, no_db: bool = False, no_redis: bool = False) -> None:
    settings = Settings.from_env()
    if no_forward:
        logger.warning("--no-forward enabled — messages will NOT be forwarded")
    if no_db:
        logger.warning("--no-db enabled — messages will NOT be saved to DB")

    routes = [r for r in JsoncRouteFile().all() if r.populate]
    logger.info(f"Loaded {len(routes)} enabled thread mappings")

    debug_fh = open(DEBUG_DUMP_PATH, "w", encoding="utf-8") if debug else None
    if debug:
        logger.info(f"Debug mode ON — dumping messages to {DEBUG_DUMP_PATH}")

    def dump(message: IncomingMessage) -> None:
        debug_fh.write(f"\n--- msg id={message.id} service={message.is_service} pinned={message.pinned} ---\n")
        debug_fh.write(repr(message.raw) + "\n")
        debug_fh.flush()

    engine = await init_db()
    archive = SqlAlchemyArchive(engine)
    queue = stop = worker = redis = None
    if no_redis:
        logger.info("Database initialized (Redis skipped — saving directly to DB)")
    else:
        redis = await connect_redis(settings.redis_url)
        queue = RedisSaveQueue(redis)
        stop = asyncio.Event()
        worker = asyncio.create_task(run_archive_worker(queue, archive, stop))
        logger.info("Database and Redis worker initialized")

    service = None
    try:
        async with Client(
            SESSION_NAME, api_id=settings.api_id, api_hash=settings.api_hash, session_string=settings.session_string
        ) as client:
            target = None
            async for dialog in client.get_dialogs():
                if dialog.chat.id == settings.source_chat_id:
                    target = dialog.chat
                    break
            if target is None:
                logger.error(f"Chat {settings.source_chat_id} not found in dialogs.")
                return
            logger.info(f"Source chat: {target.title}")

            service = PopulateService(
                PyrogramTelegram(client, settings.source_chat_id, settings.dest_chat_id),
                queue=None if no_db else queue,
                archive=None if no_db or queue else archive,
                forward=not no_forward,
                per_thread=MESSAGES_PER_THREAD,
                pause=SLEEP_BETWEEN_FORWARDS,
                on_fetched=dump if debug_fh else None,
            )
            for route in routes:
                logger.info(f"Populating: src thread {route.src_thread} → dest thread {route.dest_thread}")
                if debug_fh:
                    debug_fh.write(f"\n{'=' * 60}\nTHREAD {route.src_thread} → {route.dest_thread}\n{'=' * 60}\n")
                count = await service.populate_thread(route)
                logger.info(f"Done: forwarded {count} messages to dest thread {route.dest_thread}")
    finally:
        if debug_fh:
            debug_fh.close()
        if queue is not None:
            await drain_and_stop(queue, stop, worker)
            await redis.aclose()
            logger.info("Database and Redis closed")
        else:
            logger.info("Database closed")
        await engine.dispose()

    if service is None:
        return
    s = service.stats
    logger.info("=" * 60)
    logger.info(f"Summary — forwarded: {s.forwarded}")
    logger.info(f"FloodWait hits: {s.floodwait_count}")
    logger.info(f"FloodWait total wait: {s.floodwait_total_seconds}s")
    logger.info(f"FloodWait worst wait: {s.floodwait_max_seconds}s")
    logger.info(f"Other errors: {s.other_errors}")
    if s.floodwait_count > 0:
        logger.warning("⚠️  Got FloodWaits — consider increasing SLEEP_BETWEEN_FORWARDS to reduce ban risk")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Populate destination chat threads with forwarded messages")
    parser.add_argument("--debug", action="store_true", help=f"Dump every fetched message's repr to {DEBUG_DUMP_PATH}")
    parser.add_argument(
        "--no-forward",
        action="store_true",
        help="Fetch and optionally save messages to DB, but do not forward to destination chat",
    )
    parser.add_argument("--no-db", action="store_true", help="Skip saving messages to the database")
    parser.add_argument(
        "--no-redis",
        action="store_true",
        help="Skip Redis queue and save directly to DB (useful for local dev without Redis)",
    )
    args = parser.parse_args()
    asyncio.run(main(debug=args.debug, no_forward=args.no_forward, no_db=args.no_db, no_redis=args.no_redis))
