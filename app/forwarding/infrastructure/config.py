import os
from dataclasses import dataclass

from dotenv import load_dotenv

SESSION_NAME = "session/mi_session"  # relative to the working directory, `/app` in Docker


def _flag(name: str) -> bool:
    return os.getenv(name, "").lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    api_id: int
    api_hash: str
    session_string: str
    source_chat_id: int
    dest_chat_id: int
    redis_url: str
    dry_run_forward: bool
    dry_run_db: bool

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            api_id=int(os.environ["API_ID"]),
            api_hash=os.environ["API_HASH"],
            session_string=os.environ["SESSION_STRING"],
            source_chat_id=int(os.environ["SOURCE_GROUP_ID"]),
            dest_chat_id=int(os.environ["DEST_GROUP_ID"]),
            redis_url=os.getenv("REDIS_URL") or "redis://localhost:6379",
            dry_run_forward=_flag("DRY_RUN_FORWARD"),
            dry_run_db=_flag("DRY_RUN_DB"),
        )
