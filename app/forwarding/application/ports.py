from abc import ABC, abstractmethod

from forwarding.domain.entities import Fingerprint, IncomingMessage, Route


class RouteRepository(ABC):
    """The thread mapping: which source thread goes to which destination thread."""

    @abstractmethod
    def get(self, src_thread: int) -> Route | None: ...

    @abstractmethod
    def all(self) -> list[Route]: ...


class Telegram(ABC):
    """The Telegram account that reads the source chat and writes to the destination chat.

    Calls raise `RateLimited` when Telegram asks to wait, and `forward` raises `MessageGone`.
    """

    @abstractmethod
    async def forward(self, message_id: int, dest_thread: int) -> int | None:
        """Forward a source message; return the destination message id."""

    @abstractmethod
    async def copy_as_reply(self, message_id: int, dest_thread: int, reply_to: int) -> int:
        """Copy a source message as a reply to destination message `reply_to`; return the new id."""

    @abstractmethod
    async def pin(self, dest_message_id: int) -> None: ...

    @abstractmethod
    async def recent(self, src_thread: int, limit: int) -> list[IncomingMessage]:
        """The last `limit` messages of a source thread, newest first."""

    @abstractmethod
    async def forwarded_fingerprints(self, dest_thread: int) -> set[Fingerprint]:
        """Fingerprints of the original messages already forwarded into a destination thread."""


class MessageArchive(ABC):
    """Every source message, stored with the id of its copy in the destination chat."""

    @abstractmethod
    async def save(self, message: object, dest_telegram_id: int | None) -> None:
        """Store a transport message (or its dict from the queue)."""

    @abstractmethod
    async def dest_id_for(self, chat_id: int, telegram_id: int) -> int | None: ...


class SaveQueue(ABC):
    """Durable buffer between receiving a message and archiving it."""

    @abstractmethod
    async def push(self, message: IncomingMessage, dest_telegram_id: int | None) -> None: ...

    @abstractmethod
    async def pop(self, timeout: float) -> tuple[object, int | None] | None:
        """The next (message, dest_telegram_id), or None after `timeout` seconds."""

    @abstractmethod
    async def pending(self) -> int: ...
