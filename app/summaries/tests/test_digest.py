from summaries.domain.digest import comment_filter, has_ticker, render, utc_bounds
from summaries.tests.fakes import TOPICS, chat

TZ = TOPICS.tz


def test_day_bounds_are_local_midnights_in_utc():
    from datetime import date

    assert utc_bounds(date(2026, 12, 14), TZ) == ("2026-12-13 23:00:00", "2026-12-14 23:00:00")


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
