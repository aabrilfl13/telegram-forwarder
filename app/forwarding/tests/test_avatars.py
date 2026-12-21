import asyncio
from types import SimpleNamespace

from forwarding.infrastructure import avatars
from forwarding.infrastructure.avatars import AvatarSaver


class FakeClient:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail = fail

    async def download_media(self, file_id: str, file_name: str) -> str:
        self.calls.append((file_id, file_name))
        if self.fail:
            raise RuntimeError("boom")
        return file_name


def user(id: int, unique: str | None):
    photo = SimpleNamespace(small_file_id=f"f-{unique}", small_photo_unique_id=unique) if unique else None
    return SimpleNamespace(id=id, photo=photo)


def test_saves_each_photo_once_per_run(tmp_path, monkeypatch):
    monkeypatch.setattr(avatars, "AVATAR_DIR", tmp_path)
    client = FakeClient()
    saver = AvatarSaver(client)
    for u in (user(1, "a"), user(1, "a"), user(2, None), None, user(1, "b")):
        asyncio.run(saver.save(u))
    assert [c[0] for c in client.calls] == ["f-a", "f-b"]
    assert client.calls[0][1].endswith("/1.jpg")


def test_a_failed_download_is_not_retried_or_raised(tmp_path, monkeypatch):
    monkeypatch.setattr(avatars, "AVATAR_DIR", tmp_path)
    client = FakeClient(fail=True)
    saver = AvatarSaver(client)
    asyncio.run(saver.save(user(1, "a")))
    asyncio.run(saver.save(user(1, "a")))
    assert len(client.calls) == 1
