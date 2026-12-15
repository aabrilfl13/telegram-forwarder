import asyncio

from forwarding.application.services import ForwardService, PopulateService, drain_and_stop, run_archive_worker
from forwarding.domain.entities import Route
from forwarding.domain.errors import MessageGone, RateLimited
from forwarding.tests.fakes import FakeArchive, FakeQueue, FakeRoutes, FakeTelegram, msg, no_sleep

ROUTE = Route(src_thread=5, dest_thread=50, enabled=True, populate=True)


def forward_service(telegram: FakeTelegram, archive: FakeArchive | None = None, **kw: object) -> ForwardService:
    routes = kw.pop("routes", FakeRoutes(ROUTE))
    return ForwardService(
        routes, telegram, archive or FakeArchive(), kw.pop("queue", FakeQueue()), -100, sleep=no_sleep, **kw
    )


def test_forwards_and_queues_with_the_destination_id():
    telegram, queue = FakeTelegram(), FakeQueue()
    asyncio.run(forward_service(telegram, queue=queue).handle(msg(7)))
    assert telegram.forwarded == [(7, 50)]
    assert queue.items == [({"id": 7}, 1007)]


def test_unmapped_thread_is_skipped_and_not_archived():
    telegram, queue = FakeTelegram(), FakeQueue()
    asyncio.run(forward_service(telegram, queue=queue).handle(msg(7, thread=9)))
    assert telegram.forwarded == [] and queue.items == []


def test_disabled_thread_is_archived_without_forwarding():
    telegram, queue = FakeTelegram(), FakeQueue()
    routes = FakeRoutes(Route(5, 50, enabled=False))
    asyncio.run(forward_service(telegram, queue=queue, routes=routes).handle(msg(7)))
    assert telegram.forwarded == [] and queue.items == [({"id": 7}, None)]


def test_reply_is_copied_as_reply_to_the_destination_copy():
    telegram = FakeTelegram()
    asyncio.run(forward_service(telegram, FakeArchive({3: 1003})).handle(msg(7, reply_to=3)))
    assert telegram.copied == [(7, 50, 1003)] and telegram.forwarded == []


def test_reply_to_unknown_message_is_forwarded_plainly():
    telegram = FakeTelegram()
    asyncio.run(forward_service(telegram).handle(msg(7, reply_to=3)))
    assert telegram.forwarded == [(7, 50)] and telegram.copied == []


def test_forward_retries_once_after_flood_wait():
    telegram, queue = FakeTelegram(), FakeQueue()
    telegram.fail[7] = [RateLimited(3)]
    asyncio.run(forward_service(telegram, queue=queue).handle(msg(7)))
    assert telegram.forwarded == [(7, 50)] and queue.items == [({"id": 7}, 1007)]


def test_gone_message_is_archived_without_destination_id():
    telegram, queue = FakeTelegram(), FakeQueue()
    telegram.fail[7] = [MessageGone()]
    asyncio.run(forward_service(telegram, queue=queue).handle(msg(7)))
    assert queue.items == [({"id": 7}, None)]


def test_dry_run_db_queues_nothing():
    queue = FakeQueue()
    asyncio.run(forward_service(FakeTelegram(), queue=queue, dry_run_db=True).handle(msg(7)))
    assert queue.items == []


def test_archive_worker_saves_queued_messages_then_stops():
    async def run() -> FakeArchive:
        queue, archive, stop = FakeQueue(), FakeArchive(), asyncio.Event()
        queue.items = [({"id": 1}, 1001), ({"id": 2}, None)]
        worker = asyncio.create_task(run_archive_worker(queue, archive, stop))
        await drain_and_stop(queue, stop, worker)
        return archive

    assert asyncio.run(run()).saved == [({"id": 1}, 1001), ({"id": 2}, None)]


def test_populate_skips_service_and_already_forwarded_and_goes_oldest_first():
    recent = [msg(3), msg(2, is_service=True), msg(1, fingerprint=("user", 1, 1))]  # newest first
    telegram = FakeTelegram(recent, already={("user", 1, 1)})
    queue = FakeQueue()
    service = PopulateService(telegram, queue=queue, sleep=no_sleep)
    assert asyncio.run(service.populate_thread(ROUTE)) == 1
    assert telegram.forwarded == [(3, 50)] and queue.items == [({"id": 3}, None)]


def test_populate_pins_what_was_pinned_and_counts_flood_waits():
    telegram = FakeTelegram([msg(2, pinned=True), msg(1)])
    telegram.fail[1] = [RateLimited(4), RateLimited(6)]  # gives up on message 1
    service = PopulateService(telegram, sleep=no_sleep)
    assert asyncio.run(service.populate_thread(ROUTE)) == 1
    assert telegram.pinned == [1002]
    assert (
        service.stats.floodwait_count,
        service.stats.floodwait_total_seconds,
        service.stats.floodwait_max_seconds,
    ) == (
        2,
        10,
        6,
    )


def test_populate_without_forward_saves_straight_to_the_archive():
    telegram, archive = FakeTelegram([msg(1)]), FakeArchive()
    service = PopulateService(telegram, archive=archive, forward=False, sleep=no_sleep)
    assert asyncio.run(service.populate_thread(ROUTE)) == 1
    assert telegram.forwarded == [] and archive.saved == [({"id": 1}, None)]
