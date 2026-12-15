import asyncio

from forwarding.application.ports import MessageArchive, RouteRepository, SaveQueue, Telegram
from forwarding.domain.entities import Fingerprint, IncomingMessage, Route


def msg(id: int, thread: int = 5, reply_to: int | None = None, **kw: object) -> IncomingMessage:
    return IncomingMessage(
        id=id,
        thread_id=thread,
        reply_to_id=reply_to,
        pinned=kw.get("pinned", False),
        is_service=kw.get("is_service", False),
        fingerprint=kw.get("fingerprint", ("user", id, 1)),
        preview=f"id={id}",
        raw={"id": id},
    )


class FakeRoutes(RouteRepository):
    def __init__(self, *routes: Route) -> None:
        self.routes = {r.src_thread: r for r in routes}

    def get(self, src_thread: int) -> Route | None:
        return self.routes.get(src_thread)

    def all(self) -> list[Route]:
        return list(self.routes.values())


class FakeTelegram(Telegram):
    """Destination ids are 1000 + source id. `fail` maps a source id to the exceptions to raise, in order."""

    def __init__(self, recent: list[IncomingMessage] = (), already: set[Fingerprint] = frozenset()) -> None:
        self._recent = list(recent)
        self._already = set(already)
        self.fail: dict[int, list[Exception]] = {}
        self.pin_fail: list[Exception] = []
        self.forwarded: list[tuple[int, int]] = []
        self.copied: list[tuple[int, int, int]] = []
        self.pinned: list[int] = []

    def _maybe_fail(self, message_id: int) -> None:
        if self.fail.get(message_id):
            raise self.fail[message_id].pop(0)

    async def forward(self, message_id: int, dest_thread: int) -> int | None:
        self._maybe_fail(message_id)
        self.forwarded.append((message_id, dest_thread))
        return 1000 + message_id

    async def copy_as_reply(self, message_id: int, dest_thread: int, reply_to: int) -> int:
        self._maybe_fail(message_id)
        self.copied.append((message_id, dest_thread, reply_to))
        return 1000 + message_id

    async def pin(self, dest_message_id: int) -> None:
        if self.pin_fail:
            raise self.pin_fail.pop(0)
        self.pinned.append(dest_message_id)

    async def recent(self, src_thread: int, limit: int) -> list[IncomingMessage]:
        return self._recent[:limit]

    async def forwarded_fingerprints(self, dest_thread: int) -> set[Fingerprint]:
        return self._already


class FakeArchive(MessageArchive):
    def __init__(self, dest_ids: dict[int, int] | None = None) -> None:
        self.dest_ids = dest_ids or {}
        self.saved: list[tuple[object, int | None]] = []

    async def save(self, message: object, dest_telegram_id: int | None) -> None:
        self.saved.append((message, dest_telegram_id))

    async def dest_id_for(self, chat_id: int, telegram_id: int) -> int | None:
        return self.dest_ids.get(telegram_id)


class FakeQueue(SaveQueue):
    def __init__(self) -> None:
        self.items: list[tuple[object, int | None]] = []

    async def push(self, message: IncomingMessage, dest_telegram_id: int | None) -> None:
        self.items.append((message.raw, dest_telegram_id))

    async def pop(self, timeout: float) -> tuple[object, int | None] | None:
        await asyncio.sleep(0)  # like a blocking pop, let other tasks run
        return self.items.pop(0) if self.items else None

    async def pending(self) -> int:
        return len(self.items)


async def no_sleep(_: float) -> None:
    pass
