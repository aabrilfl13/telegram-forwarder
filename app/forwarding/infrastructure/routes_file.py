from pathlib import Path

from shared.jsonc import read_jsonc

from forwarding.application.ports import RouteRepository
from forwarding.domain.entities import Route

DEFAULT_PATH = Path(__file__).parent.parent.parent / "data" / "thread_mapping.jsonc"


class JsoncRouteFile(RouteRepository):
    """`data/thread_mapping.jsonc`, re-read on every call so toggling `enabled` takes effect live."""

    def __init__(self, path: Path = DEFAULT_PATH) -> None:
        self.path = path

    def _load(self) -> dict[str, dict]:
        return read_jsonc(self.path)["thread_mapping"]

    @staticmethod
    def _route(src: str, entry: dict) -> Route:
        return Route(int(src), int(entry["dest"]), entry.get("enabled", False), entry.get("populate", False))

    def get(self, src_thread: int) -> Route | None:
        entry = self._load().get(str(src_thread))
        return self._route(str(src_thread), entry) if entry is not None else None

    def all(self) -> list[Route]:
        return [self._route(k, v) for k, v in self._load().items()]
