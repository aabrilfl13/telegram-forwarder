import asyncio
from dataclasses import replace
from datetime import date

import pytest

from summaries.application.services import DailySummaries
from summaries.domain.entities import Person, Tab, Topic
from summaries.domain.errors import NoMessages, NoSummary
from summaries.tests.fakes import SUMMARY, TOPICS, FakeModel, FakeRepo, chat

DAY = date(2026, 12, 14)


def repo_with_a_day() -> FakeRepo:
    return FakeRepo(
        {
            1: [chat(1, "2026-12-14 10:00:00", "Compro ORCL a 180", author="Autor", reply_to=1)],
            2: [chat(2, "2026-12-14 11:00:00", "Oracle sube"), chat(3, "2026-12-14 11:30:00", "nvidia", "Leo")],
        }
    )


def test_first_configured_model_that_answers_wins_and_is_stored():
    repo = repo_with_a_day()
    off, broken, good = FakeModel("a", configured=False), FakeModel("b", RuntimeError("limit")), FakeModel("c", SUMMARY)
    summary, usage = asyncio.run(DailySummaries(repo, [off, broken, good], TOPICS).summarize_day(DAY))
    assert summary == SUMMARY and usage.model == "c"
    assert (off.calls, broken.calls) == (0, 1)
    assert repo.saved == {"2026-12-14": SUMMARY}


def test_no_summary_when_every_model_fails():
    service = DailySummaries(repo_with_a_day(), [FakeModel("b", RuntimeError("limit"))], TOPICS)
    with pytest.raises(NoSummary, match="b: limit"):
        asyncio.run(service.summarize_day(DAY))


def test_empty_day_calls_no_model():
    model = FakeModel("c", SUMMARY)
    with pytest.raises(NoMessages):
        asyncio.run(DailySummaries(FakeRepo(), [model], TOPICS).summarize_day(DAY))
    assert model.calls == 0


def test_report_has_counts_hours_and_ticker_mentions():
    repo = repo_with_a_day()
    repo.saved = {"2026-12-13": SUMMARY, "2026-12-14": {**SUMMARY, "operaciones": [{"ticker": "ORCL"}]}}
    data = asyncio.run(DailySummaries(repo, [], TOPICS).report(days=1))
    [day] = data["days"]
    assert (day["day"], day["short"], day["label"]) == ("2026-12-14", "14 dic", "lunes 14 de diciembre de 2026")
    assert day["k"] == {"feed": 1, "comments": 2, "people": 2}
    assert day["com"][12] == 2 and day["feed"][11] == 1  # Madrid hours
    assert day["ticks"][0] == ["ORCL", 2]
    assert day["msgs"][0] == {"t": "11:00", "a": "Autor", "x": "Compro ORCL a 180", "j": 1}


def test_report_day_keeps_the_night_after_midnight_last():
    repo = FakeRepo(
        {
            2: [
                chat(1, "2026-12-14 03:59:00", "aún del domingo"),
                chat(2, "2026-12-14 09:00:00", "buenos días"),
                chat(3, "2026-12-15 01:30:00", "de madrugada"),
                chat(4, "2026-12-15 04:00:00", "ya es martes"),
            ]
        }
    )
    repo.saved = {"2026-12-14": SUMMARY}
    [day] = asyncio.run(DailySummaries(repo, [], TOPICS).report(days=1))["days"]
    assert [m["t"] for m in day["msgs"]] == ["10:00", "02:30"]
    assert day["h0"] == 5 and day["com"][2] == 1


def test_report_is_none_without_summaries():
    assert asyncio.run(DailySummaries(FakeRepo(), [], TOPICS).report(7)) is None


def test_report_lists_every_day_and_adds_the_picked_one():
    repo = repo_with_a_day()
    repo.saved = {d: {**SUMMARY, "titular": d} for d in ("2026-12-10", "2026-12-11", "2026-12-13", "2026-12-14")}
    service = DailySummaries(repo, [], TOPICS)
    data = asyncio.run(service.report(days=2, pick=date(2026, 12, 10)))
    assert [d["day"] for d in data["days"]] == ["2026-12-14", "2026-12-13", "2026-12-10"]
    assert [d["titular"] for d in data["all"]] == ["2026-12-14", "2026-12-13", "2026-12-11", "2026-12-10"]
    assert data["all"][0]["short"] == "14 dic"
    unknown = asyncio.run(service.report(days=2, pick=date(2026, 1, 1)))
    assert [d["day"] for d in unknown["days"]] == ["2026-12-14", "2026-12-13"]


def test_report_groups_actions_and_analysts_by_tab():
    topics = replace(
        TOPICS,
        items=(Topic(1, "Alertas", "posts", "intradía"), Topic(2, "Charla", "chat")),
        tabs=(Tab("Intradía", (1,), ("@ana", "Bea")), Tab("Largo", (9,), ("nadie",))),
    )
    repo = FakeRepo(
        {1: [chat(1, "2026-12-14 10:00:00", "Compro ORCL", "Ana", 1, user_id=7)]},
        [Person(7, "ana", "Ana", None), Person(8, None, "Bea", None)],
    )
    acts = [
        {"estrategia": "intradía", "fuentes": []},
        {"estrategia": "general", "fuentes": ["alertas"]},
        {"estrategia": "general", "fuentes": ["Charla"]},
    ]
    repo.saved = {
        "2026-12-14": {
            **SUMMARY,
            "acciones": acts,
            "operaciones": [{"ticker": "ORCL", "tema": "Alertas"}, {"ticker": "X", "tema": "X"}],
        }
    }
    [day] = asyncio.run(DailySummaries(repo, [], topics).report(days=1))["days"]
    intra, largo = day["tabs"]
    assert intra == {
        "name": "Intradía",
        "analysts": [{"id": 7, "name": "Ana", "n": 1}, {"id": 8, "name": "Bea", "n": 0}],
        "acts": [0, 1],
        "ops": [0],
    }
    assert largo == {"name": "Largo", "analysts": [], "acts": [], "ops": []}
