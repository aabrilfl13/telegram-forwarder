import asyncio
import os

from common import (
    API_HASH,
    API_ID,
    DEST_GROUP_ID,
    SESSION_STRING,
    SOURCE_GROUP_ID,
    get_mapping_entry,
    load_thread_mapping,
)
from db import get_dest_telegram_id
from pyrogram import Client, filters
from pyrogram.errors import FloodWait, MessageIdInvalid
from pyrogram.handlers import MessageHandler
from save_queue import QUEUE_KEY, connect_redis, db_worker, enqueue
from shared.database import init_db
from shared.log import setup_logging

logger = setup_logging("listener")
logger.info(f"Loaded {len(load_thread_mapping())} thread mappings")

DRY_RUN_FORWARD = os.getenv("DRY_RUN_FORWARD", "").lower() in ("1", "true", "yes")
DRY_RUN_DB = os.getenv("DRY_RUN_DB", "").lower() in ("1", "true", "yes")

_db = None
_redis = None


def _message_summary(message) -> str:
    sender = (
        (
            getattr(message.from_user, "username", None)
            or getattr(message.from_user, "first_name", None)
            or getattr(message.sender_chat, "title", None)
            or "unknown"
        )
        if (message.from_user or message.sender_chat)
        else "unknown"
    )
    text = (message.text or message.caption or "")[:80]
    preview = f" | {text!r}" if text else " | [no text]"
    return f"id={message.id} thread={message.message_thread_id} from={sender}{preview}"


async def _do_forward(client, message, dest_thread_id: int) -> int | None:
    """Forward a message and return the dest message ID, or None on failure."""
    if DRY_RUN_FORWARD:
        logger.info(
            f"[DRY_RUN_FORWARD] Would forward message {message.id}: "
            f"src thread {message.message_thread_id or 1} → dest thread {dest_thread_id}"
        )

    try:
        result = await client.forward_messages(
            chat_id=DEST_GROUP_ID,
            from_chat_id=SOURCE_GROUP_ID,
            message_ids=message.id,
            message_thread_id=dest_thread_id,
        )
        new_msg = result[0] if isinstance(result, list) else result
        logger.info(f"Forwarded message {message.id} → dest {new_msg.id}: dest thread {dest_thread_id}")
        return new_msg.id if new_msg else None
    except MessageIdInvalid:
        logger.warning(f"Message {message.id} no longer exists — skipping")
        return None
    except FloodWait as e:
        logger.warning(f"FloodWait {e.value}s for message {message.id} — waiting and retrying")
        await asyncio.sleep(e.value)
        try:
            result = await client.forward_messages(
                chat_id=DEST_GROUP_ID,
                from_chat_id=SOURCE_GROUP_ID,
                message_ids=message.id,
                message_thread_id=dest_thread_id,
            )
            new_msg = result[0] if isinstance(result, list) else result
            logger.info(f"Forwarded message {message.id} (after FloodWait) → dest {new_msg.id}")
            return new_msg.id if new_msg else None
        except Exception as retry_e:
            logger.error(f"Failed to forward message {message.id} after FloodWait retry: {retry_e}", exc_info=True)
            return None
    except Exception as e:
        logger.error(f"Failed to forward message {message.id}: {e}", exc_info=True)
        return None


async def resend(client, message):
    logger.debug(f"Received: {_message_summary(message)}")
    src_thread_id = message.message_thread_id or 1
    entry = get_mapping_entry(src_thread_id)

    if entry is None:
        logger.warning(f"No mapping for source thread {src_thread_id} (message {message.id}) — skipping")
        return

    dest_thread_id = entry["dest"]
    dest_msg_id = None

    if not entry.get("enabled", False):
        logger.info(f"Thread {src_thread_id} disabled — skipping forward of message {message.id}")
    else:
        reply_to_id = getattr(message, "reply_to_message_id", None)
        if reply_to_id:
            dest_reply_id = await get_dest_telegram_id(_db, SOURCE_GROUP_ID, reply_to_id)
            if dest_reply_id:
                try:
                    new_msg = await client.copy_message(
                        chat_id=DEST_GROUP_ID,
                        from_chat_id=SOURCE_GROUP_ID,
                        message_id=message.id,
                        reply_to_message_id=dest_reply_id,
                        message_thread_id=dest_thread_id,
                    )
                    dest_msg_id = new_msg.id
                    logger.info(
                        f"Copied reply {message.id} → dest {new_msg.id} "
                        f"(reply to dest {dest_reply_id}): src thread {src_thread_id}"
                    )
                except Exception as e:
                    logger.error(f"Failed to copy reply for message {message.id}: {e}", exc_info=True)
            else:
                logger.warning(
                    f"No dest_telegram_id for reply_to {reply_to_id} on message {message.id} "
                    f"— forwarding without reply context"
                )
                dest_msg_id = await _do_forward(client, message, dest_thread_id)
        else:
            dest_msg_id = await _do_forward(client, message, dest_thread_id)

    if DRY_RUN_DB:
        logger.info(f"[DRY_RUN_DB] Would enqueue message {message.id} (thread {src_thread_id}) for DB save")
    elif _redis is not None:
        await enqueue(_redis, message, dest_telegram_id=dest_msg_id)


async def main():
    global _db, _redis

    if DRY_RUN_FORWARD:
        logger.warning("DRY_RUN_FORWARD enabled — messages will NOT be forwarded")
    if DRY_RUN_DB:
        logger.warning("DRY_RUN_DB enabled — messages will NOT be saved to DB or Redis")

    _db = await init_db()
    _redis = await connect_redis()

    pending = await _redis.llen(QUEUE_KEY)
    if pending:
        logger.warning(f"Found {pending} unsaved messages in Redis from previous run — replaying now")

    stop = asyncio.Event()
    worker = asyncio.create_task(db_worker(_redis, _db, stop))

    app = Client(
        "session/mi_session",
        api_id=API_ID,
        api_hash=API_HASH,
        session_string=SESSION_STRING,
    )
    app.add_handler(MessageHandler(resend, filters.chat(SOURCE_GROUP_ID) & ~filters.service))

    try:
        async with app:
            logger.info(f"Listener starting — source chat {SOURCE_GROUP_ID} → dest chat {DEST_GROUP_ID}")
            await asyncio.Event().wait()
    finally:
        stop.set()
        await worker
        await _redis.aclose()
        await _db.dispose()
        logger.info("Shutdown complete")


asyncio.run(main())
