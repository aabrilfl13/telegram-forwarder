from pyrogram import Client
from pyrogram.errors import FloodWait, MessageIdInvalid
from pyrogram.types import Message, MessageOrigin, MessageOriginChannel, MessageOriginChat, MessageOriginUser

from forwarding.application.ports import Telegram
from forwarding.domain.entities import Fingerprint, IncomingMessage
from forwarding.domain.errors import MessageGone, RateLimited


def _origin_fingerprint(origin: MessageOrigin) -> Fingerprint | None:
    if isinstance(origin, MessageOriginChannel):
        return ("channel", origin.message_id)
    if isinstance(origin, MessageOriginUser) and origin.sender_user is not None:
        return ("user", origin.date, origin.sender_user.id)
    if isinstance(origin, MessageOriginChat) and origin.sender_chat is not None:
        return ("chat", origin.date, origin.sender_chat.id)
    return None


def _src_fingerprint(message: Message) -> Fingerprint | None:
    if message.from_user is not None:
        return ("user", message.date, message.from_user.id)
    if message.sender_chat is not None:
        return ("chat", message.date, message.sender_chat.id)
    return None


def _preview(message: Message) -> str:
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
    shown = f" | {text!r}" if text else " | [no text]"
    return f"id={message.id} thread={message.message_thread_id} from={sender}{shown}"


def to_incoming(message: Message) -> IncomingMessage:
    return IncomingMessage(
        id=message.id,
        thread_id=message.message_thread_id or 1,
        reply_to_id=getattr(message, "reply_to_message_id", None),
        pinned=bool(getattr(message, "pinned", False)),
        is_service=message.service is not None,
        fingerprint=_src_fingerprint(message),
        preview=_preview(message),
        raw=message,
    )


def _first(result: Message | list[Message]) -> Message | None:
    return result[0] if isinstance(result, list) else result


class PyrogramTelegram(Telegram):
    def __init__(self, client: Client, source_chat_id: int, dest_chat_id: int) -> None:
        self.client = client
        self.source = source_chat_id
        self.dest = dest_chat_id

    async def forward(self, message_id: int, dest_thread: int) -> int | None:
        try:
            result = await self.client.forward_messages(
                chat_id=self.dest, from_chat_id=self.source, message_ids=message_id, message_thread_id=dest_thread
            )
        except FloodWait as e:
            raise RateLimited(e.value) from e
        except MessageIdInvalid as e:
            raise MessageGone() from e
        new = _first(result)
        return new.id if new else None

    async def copy_as_reply(self, message_id: int, dest_thread: int, reply_to: int) -> int:
        try:
            new = await self.client.copy_message(
                chat_id=self.dest,
                from_chat_id=self.source,
                message_id=message_id,
                reply_to_message_id=reply_to,
                message_thread_id=dest_thread,
            )
        except FloodWait as e:
            raise RateLimited(e.value) from e
        return new.id

    async def pin(self, dest_message_id: int) -> None:
        try:
            await self.client.pin_chat_message(chat_id=self.dest, message_id=dest_message_id, disable_notification=True)
        except FloodWait as e:
            raise RateLimited(e.value) from e

    async def recent(self, src_thread: int, limit: int) -> list[IncomingMessage]:
        return [
            to_incoming(m)
            async for m in self.client.search_messages(self.source, message_thread_id=src_thread, limit=limit)
        ]

    async def forwarded_fingerprints(self, dest_thread: int) -> set[Fingerprint]:
        seen = set()
        async for m in self.client.search_messages(self.dest, message_thread_id=dest_thread):
            if m.forward_origin is not None and (fp := _origin_fingerprint(m.forward_origin)) is not None:
                seen.add(fp)
        return seen
