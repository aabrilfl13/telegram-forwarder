import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from forwarding.application.ports import MessageArchive, RouteRepository, SaveQueue, Telegram
from forwarding.domain.entities import IncomingMessage, Route
from forwarding.domain.errors import MessageGone, RateLimited

logger = logging.getLogger("forwarding")

Sleep = Callable[[float], Awaitable[None]]


class ForwardService:
    """Mirror each new source message into its destination thread and queue it for the archive."""

    def __init__(
        self,
        routes: RouteRepository,
        telegram: Telegram,
        archive: MessageArchive,
        queue: SaveQueue | None,
        source_chat_id: int,
        *,
        dry_run_forward: bool = False,
        dry_run_db: bool = False,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self.routes = routes
        self.telegram = telegram
        self.archive = archive
        self.queue = queue
        self.source_chat_id = source_chat_id
        self.dry_run_forward = dry_run_forward
        self.dry_run_db = dry_run_db
        self.sleep = sleep

    async def handle(self, message: IncomingMessage) -> None:
        logger.debug(f"Received: {message.preview}")
        route = self.routes.get(message.thread_id)
        if route is None:
            logger.warning(f"No mapping for source thread {message.thread_id} (message {message.id}) — skipping")
            return

        dest_msg_id = None
        if not route.enabled:
            logger.info(f"Thread {message.thread_id} disabled — skipping forward of message {message.id}")
        elif message.reply_to_id:
            dest_msg_id = await self._reply(message, route)
        else:
            dest_msg_id = await self._forward(message, route.dest_thread)

        if self.dry_run_db:
            logger.info(f"[DRY_RUN_DB] Would enqueue message {message.id} (thread {message.thread_id}) for DB save")
        elif self.queue is not None:
            await self.queue.push(message, dest_msg_id)

    async def _reply(self, message: IncomingMessage, route: Route) -> int | None:
        """Keep the reply thread: copy as a reply to the destination copy of the replied message."""
        dest_reply_id = await self.archive.dest_id_for(self.source_chat_id, message.reply_to_id)
        if not dest_reply_id:
            logger.warning(
                f"No dest_telegram_id for reply_to {message.reply_to_id} on message {message.id} "
                f"— forwarding without reply context"
            )
            return await self._forward(message, route.dest_thread)
        try:
            new_id = await self.telegram.copy_as_reply(message.id, route.dest_thread, dest_reply_id)
            logger.info(
                f"Copied reply {message.id} → dest {new_id} "
                f"(reply to dest {dest_reply_id}): src thread {message.thread_id}"
            )
            return new_id
        except Exception as e:
            logger.error(f"Failed to copy reply for message {message.id}: {e}", exc_info=True)
            return None

    async def _forward(self, message: IncomingMessage, dest_thread: int) -> int | None:
        """Forward and return the destination message id, or None on failure. Retries once after a FloodWait."""
        if self.dry_run_forward:
            logger.info(
                f"[DRY_RUN_FORWARD] Would forward message {message.id}: "
                f"src thread {message.thread_id} → dest thread {dest_thread}"
            )
        try:
            new_id = await self.telegram.forward(message.id, dest_thread)
            logger.info(f"Forwarded message {message.id} → dest {new_id}: dest thread {dest_thread}")
            return new_id
        except MessageGone:
            logger.warning(f"Message {message.id} no longer exists — skipping")
            return None
        except RateLimited as e:
            logger.warning(f"FloodWait {e.seconds}s for message {message.id} — waiting and retrying")
            await self.sleep(e.seconds)
            try:
                new_id = await self.telegram.forward(message.id, dest_thread)
                logger.info(f"Forwarded message {message.id} (after FloodWait) → dest {new_id}")
                return new_id
            except Exception as retry_e:
                logger.error(f"Failed to forward message {message.id} after FloodWait retry: {retry_e}", exc_info=True)
                return None
        except Exception as e:
            logger.error(f"Failed to forward message {message.id}: {e}", exc_info=True)
            return None


async def run_archive_worker(queue: SaveQueue, archive: MessageArchive, stop: asyncio.Event) -> None:
    """Single consumer: pop queued messages and archive them one at a time until `stop` is set."""
    logger.info("DB worker started")
    while not stop.is_set():
        try:
            item = await queue.pop(timeout=1)
            if item is not None:
                await archive.save(*item)
        except Exception as exc:
            logger.error(f"DB worker error: {exc}")
    logger.info("DB worker stopped")


async def drain_and_stop(queue: SaveQueue, stop: asyncio.Event, worker: asyncio.Task) -> None:
    """Wait for every queued message to be archived, then stop the worker."""
    pending = await queue.pending()
    if pending:
        logger.info(f"Draining {pending} remaining messages from queue before exit…")
    while await queue.pending() > 0:
        await asyncio.sleep(0.1)
    stop.set()
    await worker


@dataclass
class PopulateStats:
    forwarded: int = 0
    floodwait_count: int = 0
    floodwait_total_seconds: int = 0
    floodwait_max_seconds: int = 0
    other_errors: int = 0

    def flood(self, seconds: int) -> None:
        self.floodwait_count += 1
        self.floodwait_total_seconds += seconds
        self.floodwait_max_seconds = max(self.floodwait_max_seconds, seconds)


class PopulateService:
    """Backfill destination threads with the last messages of their source threads, skipping ones already there."""

    def __init__(
        self,
        telegram: Telegram,
        *,
        queue: SaveQueue | None = None,
        archive: MessageArchive | None = None,
        forward: bool = True,
        per_thread: int = 10,
        pause: float = 0.75,
        on_fetched: Callable[[IncomingMessage], None] | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        """Saves through `queue` if given, else straight to `archive`, else not at all."""
        self.telegram = telegram
        self.queue = queue
        self.archive = archive
        self.forward = forward
        self.per_thread = per_thread
        self.pause = pause
        self.on_fetched = on_fetched
        self.sleep = sleep
        self.stats = PopulateStats()

    async def populate_thread(self, route: Route) -> int:
        """Return how many messages were forwarded (or would be, without `forward`)."""
        pending = []
        for message in await self.telegram.recent(route.src_thread, self.per_thread):
            if self.on_fetched:
                self.on_fetched(message)
            if not message.is_service:
                pending.append(message)
        if not pending:
            logger.info(f"No messages in source thread {route.src_thread}")
            return 0

        already = await self.telegram.forwarded_fingerprints(route.dest_thread)
        logger.info(f"Found {len(already)} already-forwarded messages in dest thread {route.dest_thread}")

        forwarded = pinned = 0
        for message in reversed(pending):  # oldest first
            if message.fingerprint is not None and message.fingerprint in already:
                logger.debug(f"Skipping message {message.id} — already in dest thread {route.dest_thread}")
                continue
            await self._save(message)

            if not self.forward:
                logger.info(
                    f"[--no-forward] Would forward message {message.id}: "
                    f"src thread {route.src_thread} → dest thread {route.dest_thread}"
                )
                forwarded += 1
                continue

            new_id = await self._forward(message, route)
            if new_id is not None:
                forwarded += 1
                if message.pinned and await self._pin(new_id):
                    pinned += 1
                    logger.info(
                        f"📌 Pinned {new_id} in dest thread {route.dest_thread} (was pinned in source as {message.id})"
                    )
            await self.sleep(self.pause)

        if pinned:
            logger.info(f"Pinned {pinned} messages in dest thread {route.dest_thread}")
        self.stats.forwarded += forwarded
        return forwarded

    async def _save(self, message: IncomingMessage) -> None:
        if self.queue is not None:
            await self.queue.push(message, None)
        elif self.archive is not None:
            try:
                await self.archive.save(message.raw, None)
            except Exception as exc:
                logger.error(f"DB save failed for message {message.id}: {exc}")

    async def _forward(self, message: IncomingMessage, route: Route) -> int | None:
        try:
            return await self.telegram.forward(message.id, route.dest_thread)
        except RateLimited as e:
            self.stats.flood(e.seconds)
            logger.warning(
                f"⚠️  FloodWait #{self.stats.floodwait_count}: {e.seconds}s on message {message.id} "
                f"(thread {route.src_thread}) — sleeping. Total wait so far: {self.stats.floodwait_total_seconds}s"
            )
            await self.sleep(e.seconds + 1)
            try:
                return await self.telegram.forward(message.id, route.dest_thread)
            except RateLimited as e2:
                self.stats.flood(e2.seconds)
                logger.warning(f"⚠️  FloodWait on retry: {e2.seconds}s — giving up on message {message.id}")
            except Exception as e2:
                logger.error(f"Retry failed for {message.id}: {e2}")
        except Exception as e:
            self.stats.other_errors += 1
            logger.error(
                f"Failed to forward {message.id} (src thread {route.src_thread} → dest thread {route.dest_thread}): {e}"
            )
        return None

    async def _pin(self, dest_message_id: int) -> bool:
        try:
            await self.telegram.pin(dest_message_id)
            return True
        except RateLimited as e:
            logger.warning(f"⚠️  FloodWait {e.seconds}s while pinning {dest_message_id}")
            await self.sleep(e.seconds + 1)
            try:
                await self.telegram.pin(dest_message_id)
                return True
            except Exception as e2:
                logger.error(f"Pin retry failed for {dest_message_id}: {e2}")
                return False
        except Exception as e:
            logger.error(f"Failed to pin {dest_message_id}: {e}")
            return False
