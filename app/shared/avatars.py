"""Where the listener keeps users' profile photos and the web app reads them: the shared data volume."""

from pathlib import Path

AVATAR_DIR = Path(__file__).parent.parent / "data" / "avatars"


def avatar_path(user_id: int) -> Path:
    return AVATAR_DIR / f"{user_id}.jpg"
