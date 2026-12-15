import asyncio
import json
import re
import urllib.request

from summaries.application.ports import SummaryModel
from summaries.domain.entities import Usage
from summaries.domain.summary import SUMMARY_SCHEMA, SYSTEM_PROMPT


class Nemotron(SummaryModel):
    """Nemotron on NVIDIA's OpenAI-compatible API (free tier, key from build.nvidia.com)."""

    name = "nvidia"

    def __init__(
        self,
        api_key: str | None,
        model: str = "nvidia/nemotron-3-super-120b-a12b",
        base_url: str = "https://integrate.api.nvidia.com/v1",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

    def configured(self) -> bool:
        return bool(self.api_key)

    def _request(self, digest: str) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": digest}],
            "temperature": 0.2,
            "max_tokens": 8000,
            "response_format": {"type": "json_schema", "json_schema": {"name": "resumen", "schema": SUMMARY_SCHEMA}},
            "chat_template_kwargs": {"enable_thinking": False},
        }
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)

    async def summarize(self, digest: str) -> tuple[dict, Usage]:
        out = await asyncio.to_thread(self._request, digest)
        return parse_answer(out, self.model)


def parse_answer(out: dict, model: str) -> tuple[dict, Usage]:
    """The summary from a chat completion: without `<think>` or text around the JSON, with every required key."""
    content = re.sub(r"<think>.*?(</think>|$)", "", out["choices"][0]["message"]["content"] or "", flags=re.S)
    result = json.loads(content[content.find("{") : content.rfind("}") + 1])
    missing = set(SUMMARY_SCHEMA["required"]) - set(result)
    if missing:
        raise RuntimeError(f"Nemotron answer misses {sorted(missing)}")
    usage = out.get("usage", {})
    return result, Usage(
        model=out.get("model", model),
        input_tokens=usage.get("prompt_tokens", 0),
        output_tokens=usage.get("completion_tokens", 0),
    )
