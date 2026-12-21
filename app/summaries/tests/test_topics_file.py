from pathlib import Path

import pytest

from summaries.infrastructure.factory import topics_from_env


def test_reads_topics_file(tmp_path: Path):
    f = tmp_path / "t.jsonc"
    f.write_text(
        '// c\n{"summary_topics": [{"topic": 10, "name": "A", "kind": "posts", "strategy": "corto"},'
        ' {"topic": 30, "name": "C"},]}'
    )
    topics = topics_from_env(f)
    assert [(t.id, t.label, t.posts) for t in topics.items] == [(10, "A (estrategia: corto)", True), (30, "C", False)]
    assert topics.chats == [30]


def test_falls_back_to_env_vars(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SUMMARY_FEED_TOPIC", "1")
    monkeypatch.setenv("SUMMARY_COMMENTS_TOPIC", "2")
    assert [t.id for t in topics_from_env(tmp_path / "missing.jsonc").items] == [1, 2]


def test_rejects_unknown_kind(tmp_path: Path):
    f = tmp_path / "t.jsonc"
    f.write_text('{"summary_topics": [{"topic": 1, "name": "A", "kind": "feed"}]}')
    with pytest.raises(ValueError, match="kind"):
        topics_from_env(f)


def test_stored_titles_win_over_configured_names(tmp_path: Path):
    f = tmp_path / "t.jsonc"
    f.write_text('{"summary_topics": [{"topic": 1, "name": "Old"}, {"topic": 2, "name": "Kept"}, {"topic": 3}]}')
    topics = topics_from_env(f).named({1: "Renamed"})
    assert [t.name for t in topics.items] == ["Renamed", "Kept", "Tema 3"]


def test_reads_tabs(tmp_path: Path):
    f = tmp_path / "t.jsonc"
    f.write_text(
        '{"summary_topics": [{"topic": 1}, {"topic": 2}],'
        ' "tabs": [{"name": "Corto", "topics": [1, 2], "analysts": ["@ana", 42]}, {"name": "Largo"}]}'
    )
    tabs = topics_from_env(f).tabs
    assert [(t.name, t.topics, t.analysts) for t in tabs] == [("Corto", (1, 2), ("@ana", "42")), ("Largo", (), ())]


def test_no_tabs_without_the_key(tmp_path: Path):
    f = tmp_path / "t.jsonc"
    f.write_text('{"summary_topics": [{"topic": 1}]}')
    assert topics_from_env(f).tabs == ()
