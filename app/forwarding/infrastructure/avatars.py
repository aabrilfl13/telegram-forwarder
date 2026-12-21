from pyrogram import Client
from pyrogram.types import User
from shared.avatars import AVATAR_DIR, avatar_path
from shared.log import setup_logging

logger = setup_logging("avatars")


class AvatarSaver:
    """Saves the small profile photo of each user who writes, so the report can show it next to their name."""

    def __init__(self, client: Client) -> None:
        self.client = client
        self.seen: dict[int, str] = {}  # user id -> photo this run already saved or tried

    async def save(self, user: User | None) -> None:
        photo = getattr(user, "photo", None)
        if photo is None or self.seen.get(user.id) == photo.small_photo_unique_id:
            return
        self.seen[user.id] = photo.small_photo_unique_id  # also on failure: one try per photo and run
        try:
            AVATAR_DIR.mkdir(parents=True, exist_ok=True)
            await self.client.download_media(photo.small_file_id, file_name=str(avatar_path(user.id)))
        except Exception as e:  # a missing photo never stops forwarding
            logger.warning(f"Profile photo of user {user.id} not saved: {e}")
