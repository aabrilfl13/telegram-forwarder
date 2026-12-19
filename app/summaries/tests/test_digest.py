from summaries.domain.digest import comment_filter, has_ticker, render, utc_bounds
from summaries.tests.fakes import TOPICS, chat

TZ = TOPICS.tz


def test_day_runs_from_5_to_5_local_in_utc():
    from datetime import date, time

    assert utc_bounds(date(2026, 12, 14), TZ, time(5)) == ("2026-12-14 04:00:00", "2026-12-15 04:00:00")
    # the night summer time ends is 25 hours long
    assert utc_bounds(date(2026, 10, 24), TZ, time(5)) == ("2026-10-24 03:00:00", "2026-10-25 04:00:00")
    # another start hour, as `SUMMARY_DAY_START_HOUR` sets it
    assert utc_bounds(date(2026, 12, 14), TZ, time(8)) == ("2026-12-14 07:00:00", "2026-12-15 07:00:00")


def test_render_merges_runs_and_marks_only_real_replies():
    rows = [
        chat(1, "2026-12-14 09:00:00", "hola https://www.x.com/a/b"),
        chat(2, "2026-12-14 09:01:00", "sigo"),
        chat(3, "2026-12-14 09:02:00", "ok", author="Leo", reply_to=1, reply_author="Ana"),
        chat(4, "2026-12-14 09:03:00", "root", author="Eva", reply_author="Autor"),  # replies to the topic root
    ]
    assert render(rows, 2, TZ) == [
        "10:00 Ana: hola <x.com> / sigo",
        "10:02 Leo: (→Ana) ok",
        "10:03 Eva: root",
    ]


def test_comment_filter_keeps_long_ticker_or_replied_comments():
    rows = [
        chat(1, "d", "x" * 80),
        chat(2, "d", "compro NVDA"),
        chat(3, "d", "corto"),
        chat(4, "d", "a", reply_to=3),
        chat(5, "d", "b", reply_to=3),
        chat(6, "d", "nada que ver"),
    ]
    keep = comment_filter(rows, 2)
    assert [r.telegram_id for r in rows if keep(r)] == [1, 2, 3]


def test_common_capitalized_words_are_not_tickers():
    assert has_ticker("vendo $orcl") and has_ticker("ORCL sube")
    assert not has_ticker("OK, HOY NO")


def test_digest_has_a_section_per_topic_with_its_strategy():
    from datetime import date

    from summaries.domain.digest import build_digest
    from summaries.domain.entities import Topic, Topics

    topics = Topics((Topic(1, "Alertas", "posts", "intradía"), Topic(2, "Charla", "chat")), TZ)
    rows = {1: [chat(1, "2026-12-14 09:00:00", "Compro ORCL", reply_to=1)], 2: [chat(2, "2026-12-14 09:05:00", "hola")]}
    digest, stats = build_digest(date(2026, 12, 14), topics, rows)
    assert "## Alertas (estrategia: intradía): 1 mensajes\n10:00 Ana: Compro ORCL\n" in digest
    assert "## Charla: 1 mensajes, filtrados\n\n" in digest  # "hola" is filtered out
    assert stats == {"msgs": 2, "lines": 1}
