"""The database schema the forwarder owns, and the engine every module uses."""

import os
from pathlib import Path

from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    event,
    func,
    text,
)
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.sql.dml import Insert

from shared.log import setup_logging

logger = setup_logging("db")

DB_PATH = Path(__file__).parent.parent / "data" / "messages.db"
DEFAULT_URL = f"sqlite+aiosqlite:///{DB_PATH}"


def database_url() -> str:
    return os.getenv("DATABASE_URL") or DEFAULT_URL


metadata = MetaData()

chats = Table(
    "chats",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("title", Text),
    Column("type", String(32)),
    Column("username", String(128)),
    Column("updated_at", Text, server_default=func.current_timestamp()),
)

topics = Table(
    "topics",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("chat_id", BigInteger, ForeignKey("chats.id", ondelete="CASCADE"), nullable=False),
    Column("telegram_topic_id", Integer, nullable=False),
    Column("name", Text),
    Column("mirror_topic_id", Integer, ForeignKey("topics.id")),
    UniqueConstraint("chat_id", "telegram_topic_id"),
)

telegram_users = Table(
    "telegram_users",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("username", String(128)),
    Column("first_name", Text),
    Column("last_name", Text),
    Column("is_bot", Integer, nullable=False, server_default="0"),
    Column("photo_small_file_id", Text),
    Column("photo_big_file_id", Text),
    Column("updated_at", Text, server_default=func.current_timestamp()),
)

messages = Table(
    "messages",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("telegram_id", BigInteger, nullable=False),
    Column("chat_id", BigInteger, ForeignKey("chats.id"), nullable=False),
    Column("topic_id", Integer, ForeignKey("topics.id")),
    Column("user_id", BigInteger, ForeignKey("telegram_users.id")),
    Column("text", Text),
    Column("date", Text, nullable=False),
    Column("reply_to_telegram_id", BigInteger),
    Column("reply_to_top_telegram_id", BigInteger),
    Column("reply_to_user_id", BigInteger, ForeignKey("telegram_users.id")),
    Column("reply_to_text", Text),
    Column("has_media", Integer, nullable=False, server_default="0"),
    Column("media_type", String(32)),
    Column("dest_telegram_id", BigInteger),
    Column("raw_json", Text),
    Column("created_at", Text, server_default=func.current_timestamp()),
    UniqueConstraint("chat_id", "telegram_id"),
)

media_files = Table(
    "media_files",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("message_id", Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
    Column("file_id", Text),
    Column("file_unique_id", Text),
    Column("media_type", String(32), nullable=False),
    Column("file_name", Text),
    Column("mime_type", String(128)),
    Column("file_size", Integer),
    Column("width", Integer),
    Column("height", Integer),
    Column("duration", Integer),
    Column("local_path", Text),
    Column("downloaded", Integer, nullable=False, server_default="0"),
    Column("created_at", Text, server_default=func.current_timestamp()),
)

analyses = Table(
    "analyses",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("message_id", Integer, ForeignKey("messages.id")),
    Column("topic_id", Integer, ForeignKey("topics.id")),
    Column("analysis_type", String(64), nullable=False),
    Column("model", String(64), nullable=False),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("result_json", Text),
    Column("created_at", Text, server_default=func.current_timestamp()),
)


def upsert(engine: AsyncEngine, table: Table) -> Insert:
    """Return a dialect-aware insert that supports on_conflict_do_update."""
    if engine.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        from sqlalchemy.dialects.postgresql import insert
    return insert(table)


async def init_db(url: str | None = None) -> AsyncEngine:
    db_url = url or database_url()
    engine = create_async_engine(db_url)

    if engine.dialect.name == "sqlite":

        @event.listens_for(engine.sync_engine, "connect")
        def _set_pragmas(dbapi_conn: object, _: object) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
        await _migrate(conn)

    logger.info(f"Database ready — {db_url}")
    return engine


async def _migrate(conn: AsyncConnection) -> None:
    """Add columns and indexes introduced after the initial schema, safe to run on existing DBs."""
    # before the ALTERs: on Postgres a failed ALTER aborts the transaction
    await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_messages_topic_date ON messages (topic_id, date)"))
    new_cols = [
        ("telegram_users", "photo_small_file_id", "TEXT"),
        ("telegram_users", "photo_big_file_id", "TEXT"),
        ("messages", "reply_to_top_telegram_id", "INTEGER"),
        ("messages", "reply_to_user_id", "INTEGER"),
        ("messages", "reply_to_text", "TEXT"),
        ("messages", "dest_telegram_id", "INTEGER"),
    ]
    for table, col, col_type in new_cols:
        try:
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
        except Exception:
            pass  # column already exists
