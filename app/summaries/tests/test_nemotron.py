import json

import pytest

from summaries.infrastructure.nemotron import parse_answer
from summaries.tests.fakes import SUMMARY


def answer(content: str) -> dict:
    return {
        "model": "nv",
        "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        "choices": [{"message": {"content": content}}],
    }


def test_strips_thinking_and_text_around_the_json():
    summary, usage = parse_answer(answer(f"<think>hmm</think>Aquí está:\n```json\n{json.dumps(SUMMARY)}\n```"), "x")
    assert summary == SUMMARY and (usage.model, usage.input_tokens, usage.output_tokens) == ("nv", 3, 4)


def test_rejects_an_answer_missing_keys():
    with pytest.raises(RuntimeError, match="misses"):
        parse_answer(answer('{"animo": "mixto"}'), "x")
