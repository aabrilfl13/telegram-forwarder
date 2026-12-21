import json
from datetime import date

from shared.database import analyses
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncEngine

from summaries.application.ports import SummaryRepository
from summaries.domain.entities import ChatMessage, Person, Usage

SUMMARY_TYPE = "daily_summary"


class SqlAlchemySummaryRepository(SummaryRepository):
    """Messages from the forwarder's tables; summaries in `analyses`, attached to `topic`."""

    def __init__(self, engine: AsyncEngine, topic: int) -> None:
        self.engine = engine
        self.topic = topic

    async def messages(self, topic: int, start: str, end: str) -> list[ChatMessage]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                text(
                    """
                    SELECT m.telegram_id, m.date, m.text, m.reply_to_telegram_id,
                           COALESCE(u.first_name, u.username, '?') AS author,
                           COALESCE(ru.first_name, ru.username) AS reply_author, m.user_id
                    FROM messages m
                    JOIN topics t ON t.id = m.topic_id
                    LEFT JOIN telegram_users u ON u.id = m.user_id
                    LEFT JOIN telegram_users ru ON ru.id = m.reply_to_user_id
                    WHERE t.telegram_topic_id = :topic AND m.date >= :start AND m.date < :end
                      AND m.text IS NOT NULL AND m.text != ''
                    ORDER BY m.date
                    """
                ),
                {"topic": topic, "start": start, "end": end},
            )
            return [ChatMessage(*r) for r in rows.all()]

    async def people(self, topics: list[int], start: str, end: str) -> int:
        async with self.engine.connect() as conn:
            return await conn.scalar(
                text(
                    # a subquery, not a JOIN, so SQLite uses `ix_messages_topic_date` instead of scanning `messages`
                    "SELECT COUNT(DISTINCT user_id) FROM messages "
                    "WHERE topic_id IN (SELECT id FROM topics WHERE telegram_topic_id IN :topics) "
                    "AND date >= :start AND date < :end"
                ).bindparams(bindparam("topics", expanding=True)),
                {"topics": topics, "start": start, "end": end},
            )

    async def users(self, keys: list[str]) -> list[Person]:
        ids = [int(k) for k in keys if k.strip().isdigit()]
        names = [k.strip().lstrip("@").lower() for k in keys]
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT id, username, first_name, last_name FROM telegram_users "
                    "WHERE id IN :ids OR LOWER(username) IN :names OR LOWER(first_name) IN :names "
                    "OR LOWER(first_name || ' ' || last_name) IN :names"
                ).bindparams(bindparam("ids", expanding=True), bindparam("names", expanding=True)),
                {"ids": ids, "names": names},
            )
            return [Person(*r) for r in rows.all()]

    async def topic_names(self, topics: list[int]) -> dict[int, str]:
        async with self.engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT telegram_topic_id, MAX(name) FROM topics "
                    "WHERE telegram_topic_id IN :topics AND name IS NOT NULL GROUP BY telegram_topic_id"
                ).bindparams(bindparam("topics", expanding=True)),
                {"topics": topics},
            )
            return dict(rows.all())

    async def save(self, day: date, summary: dict, usage: Usage) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(analyses.create, checkfirst=True)  # a DB copy may predate the table
            await conn.execute(
                text(
                    """
                    INSERT INTO analyses (topic_id, analysis_type, model, input_tokens, output_tokens, result_json)
                    SELECT id, :type, :model, :inp, :out, :result FROM topics WHERE telegram_topic_id = :topic
                    """
                ),
                {
                    "type": SUMMARY_TYPE,
                    "model": usage.model,
                    "inp": usage.input_tokens,
                    "out": usage.output_tokens,
                    "result": json.dumps({"day": day.isoformat(), **summary}, ensure_ascii=False),
                    "topic": self.topic,
                },
            )

    async def summaries(self) -> dict[str, dict]:
        async with self.engine.begin() as conn:
            await conn.run_sync(analyses.create, checkfirst=True)
            rows = await conn.execute(
                text("SELECT result_json FROM analyses WHERE analysis_type = :type ORDER BY id"), {"type": SUMMARY_TYPE}
            )
            latest = {}  # later rows of the same day win
            for (raw,) in rows.all():
                r = json.loads(raw)
                latest[r.pop("day")] = r
            return latest
