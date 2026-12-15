import json

from pyrogram.types import Message
from shared.database import chats, media_files, messages, telegram_users, topics, upsert
from shared.log import setup_logging
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from forwarding.application.ports import MessageArchive

logger = setup_logging("db")


async def _upsert_chat(engine: AsyncEngine, conn: AsyncConnection, chat) -> int:
    type_ = str(chat.type).split(".")[-1].lower() if getattr(chat, "type", None) else None
    ins = upsert(engine, chats).values(
        id=chat.id,
        title=getattr(chat, "title", None),
        type=type_,
        username=getattr(chat, "username", None),
    )
    await conn.execute(
        ins.on_conflict_do_update(
            index_elements=["id"],
            set_={
                "title": ins.excluded.title,
                "type": ins.excluded.type,
                "username": ins.excluded.username,
                "updated_at": func.current_timestamp(),
            },
        )
    )
    return chat.id


async def _upsert_topic(
    engine: AsyncEngine,
    conn: AsyncConnection,
    chat_id: int,
    telegram_topic_id: int,
    name: str | None = None,
) -> int:
    ins = upsert(engine, topics).values(
        chat_id=chat_id,
        telegram_topic_id=telegram_topic_id,
        name=name,
    )
    result = await conn.execute(
        ins.on_conflict_do_update(
            index_elements=["chat_id", "telegram_topic_id"],
            set_={"name": func.coalesce(ins.excluded.name, topics.c.name)},
        ).returning(topics.c.id)
    )
    return result.scalar_one()


async def _upsert_telegram_user(
    engine: AsyncEngine,
    conn: AsyncConnection,
    telegram_user,
) -> int | None:
    if telegram_user is None:
        return None
    photo = getattr(telegram_user, "photo", None)
    ins = upsert(engine, telegram_users).values(
        id=telegram_user.id,
        username=getattr(telegram_user, "username", None),
        first_name=getattr(telegram_user, "first_name", None),
        last_name=getattr(telegram_user, "last_name", None),
        is_bot=int(getattr(telegram_user, "is_bot", False)),
        photo_small_file_id=getattr(photo, "small_file_id", None),
        photo_big_file_id=getattr(photo, "big_file_id", None),
    )
    await conn.execute(
        ins.on_conflict_do_update(
            index_elements=["id"],
            set_={
                "username": ins.excluded.username,
                "first_name": ins.excluded.first_name,
                "last_name": ins.excluded.last_name,
                "photo_small_file_id": func.coalesce(
                    ins.excluded.photo_small_file_id, telegram_users.c.photo_small_file_id
                ),
                "photo_big_file_id": func.coalesce(ins.excluded.photo_big_file_id, telegram_users.c.photo_big_file_id),
                "updated_at": func.current_timestamp(),
            },
        )
    )
    return telegram_user.id


_MEDIA_ATTRS = [
    ("photo", "photo"),
    ("video", "video"),
    ("document", "document"),
    ("audio", "audio"),
    ("voice", "voice"),
    ("sticker", "sticker"),
    ("animation", "animation"),
    ("video_note", "video_note"),
]


class _NS:
    """Recursively wraps a dict so nested keys are accessible as attributes.
    Lets save_message() work on both live Pyrogram Message objects and
    plain dicts deserialized from Redis."""

    def __init__(self, d: dict):
        for k, v in d.items():
            setattr(self, k, _NS(v) if isinstance(v, dict) else v)


def _to_msg(source) -> "_NS | Message":
    return _NS(source) if isinstance(source, dict) else source


def _extract_media(message: Message) -> tuple[str | None, object | None]:
    for attr, media_type in _MEDIA_ATTRS:
        obj = getattr(message, attr, None)
        if obj is not None:
            return media_type, obj
    return None, None


async def link_mirror_topics(
    engine: AsyncEngine,
    src_chat_id: int,
    src_telegram_topic_id: int,
    dest_chat_id: int,
    dest_telegram_topic_id: int,
) -> None:
    """Set mirror_topic_id on both source and destination topic rows."""
    async with engine.begin() as conn:
        src_id = await _upsert_topic(engine, conn, src_chat_id, src_telegram_topic_id)
        dest_id = await _upsert_topic(engine, conn, dest_chat_id, dest_telegram_topic_id)
        await conn.execute(topics.update().where(topics.c.id == src_id).values(mirror_topic_id=dest_id))
        await conn.execute(topics.update().where(topics.c.id == dest_id).values(mirror_topic_id=src_id))


def _to_raw_json(source) -> str | None:
    """Serialize a Pyrogram Message or plain dict to a JSON string for raw_json storage."""
    try:
        if isinstance(source, dict):
            return json.dumps(source, default=str)
        return str(source)  # Pyrogram Object.__str__ returns JSON via Object.default
    except Exception:
        return None


async def get_dest_telegram_id(engine: AsyncEngine, chat_id: int, telegram_id: int) -> int | None:
    """Return the dest_telegram_id for a source message, or None if not found/set."""
    async with engine.connect() as conn:
        logger.debug(f"Looking up dest_telegram_id for chat {chat_id} telegram_id {telegram_id}")
        result = await conn.execute(
            select(messages.c.dest_telegram_id)
            .where(messages.c.chat_id == chat_id)
            .where(messages.c.telegram_id == telegram_id)
        )
        row = result.fetchone()
        logger.debug(f"Lookup result: {row[0] if row else None}")
        return row[0] if row else None


async def save_message(engine: AsyncEngine, message, dest_telegram_id: int | None = None) -> int:
    """Persist a Telegram message and its media. Accepts a Pyrogram Message or a
    plain dict (e.g. deserialized from Redis). Returns the messages.id row id."""
    raw_json = _to_raw_json(message)
    message = _to_msg(message)
    media_type, media_obj = _extract_media(message)
    msg_text = getattr(message, "text", None) or getattr(message, "caption", None)
    date = getattr(message, "date", None)
    date_str = date.isoformat() if hasattr(date, "isoformat") else (str(date) if date else None)

    async with engine.begin() as conn:
        await _upsert_chat(engine, conn, message.chat)
        topic_name = getattr(getattr(message, "topic", None), "title", None)  # keeps up with renames
        topic_row_id = await _upsert_topic(engine, conn, message.chat.id, message.message_thread_id or 1, topic_name)
        telegram_user_row_id = await _upsert_telegram_user(engine, conn, message.from_user)

        reply_msg = getattr(message, "reply_to_message", None)
        reply_to_top_telegram_id = getattr(message, "reply_to_top_message_id", None)
        reply_to_user_row_id = None
        reply_to_text = None
        if reply_msg is not None:
            reply_to_user_row_id = await _upsert_telegram_user(engine, conn, getattr(reply_msg, "from_user", None))
            reply_to_text = getattr(reply_msg, "text", None) or getattr(reply_msg, "caption", None)

        ins = upsert(engine, messages).values(
            telegram_id=message.id,
            chat_id=message.chat.id,
            topic_id=topic_row_id,
            user_id=telegram_user_row_id,
            text=msg_text,
            date=date_str,
            reply_to_telegram_id=message.reply_to_message_id,
            reply_to_top_telegram_id=reply_to_top_telegram_id,
            reply_to_user_id=reply_to_user_row_id,
            reply_to_text=reply_to_text,
            has_media=int(media_obj is not None),
            media_type=media_type,
            dest_telegram_id=dest_telegram_id,
            raw_json=raw_json,
        )
        result = await conn.execute(
            ins.on_conflict_do_update(
                index_elements=["chat_id", "telegram_id"],
                set_={
                    "text": func.coalesce(ins.excluded.text, messages.c.text),
                    "user_id": func.coalesce(ins.excluded.user_id, messages.c.user_id),
                    "reply_to_user_id": func.coalesce(ins.excluded.reply_to_user_id, messages.c.reply_to_user_id),
                    "reply_to_text": func.coalesce(ins.excluded.reply_to_text, messages.c.reply_to_text),
                    "has_media": ins.excluded.has_media,
                    "media_type": func.coalesce(ins.excluded.media_type, messages.c.media_type),
                    "dest_telegram_id": func.coalesce(ins.excluded.dest_telegram_id, messages.c.dest_telegram_id),
                },
            ).returning(messages.c.id)
        )
        message_row_id = result.scalar_one()

        if media_obj is not None:
            exists = await conn.execute(select(media_files.c.id).where(media_files.c.message_id == message_row_id))
            if exists.fetchone() is None:
                await conn.execute(
                    media_files.insert().values(
                        message_id=message_row_id,
                        file_id=getattr(media_obj, "file_id", None),
                        file_unique_id=getattr(media_obj, "file_unique_id", None),
                        media_type=media_type,
                        file_name=getattr(media_obj, "file_name", None),
                        mime_type=getattr(media_obj, "mime_type", None),
                        file_size=getattr(media_obj, "file_size", None),
                        width=getattr(media_obj, "width", None),
                        height=getattr(media_obj, "height", None),
                        duration=getattr(media_obj, "duration", None),
                    )
                )

    logger.debug(
        f"Saved message telegram_id={message.id} chat={message.chat.id} "
        f"topic={message.message_thread_id or 1} media={media_type or 'none'} → row_id={message_row_id}"
    )
    return message_row_id


class SqlAlchemyArchive(MessageArchive):
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def save(self, message: object, dest_telegram_id: int | None) -> None:
        await save_message(self.engine, message, dest_telegram_id=dest_telegram_id)

    async def dest_id_for(self, chat_id: int, telegram_id: int) -> int | None:
        return await get_dest_telegram_id(self.engine, chat_id, telegram_id)
