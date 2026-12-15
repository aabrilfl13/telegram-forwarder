import asyncio
import json
import shutil

from summaries.application.ports import SummaryModel
from summaries.domain.entities import Usage
from summaries.domain.summary import SUMMARY_SCHEMA, SYSTEM_PROMPT


class ClaudeCode(SummaryModel):
    """Claude Code (`claude -p`), signed in with the Claude subscription.

    Auth: `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. An `ANTHROPIC_API_KEY`, if set, wins over it.
    """

    name = "claude"

    def __init__(self, model: str = "sonnet") -> None:
        self.model = model  # a Claude Code alias or full model name

    def configured(self) -> bool:
        return shutil.which("claude") is not None

    async def summarize(self, digest: str) -> tuple[dict, Usage]:
        proc = await asyncio.create_subprocess_exec(
            "claude",
            "-p",
            "Resume el día de este digest.",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(SUMMARY_SCHEMA),
            "--system-prompt",
            SYSTEM_PROMPT,
            "--model",
            self.model,
            "--tools",
            "",
            "--no-session-persistence",
            "--strict-mcp-config",  # no MCP servers from the user's settings
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(digest.encode()), timeout=600)
        try:
            out = json.loads(stdout)
        except json.JSONDecodeError:
            out = {}
        if proc.returncode or out.get("is_error") or "structured_output" not in out:  # e.g. declined or limit hit
            raise RuntimeError(f"claude -p failed ({proc.returncode}): {out.get('result') or stderr.decode()[-500:]}")
        usage = out.get("usage", {})
        return out["structured_output"], Usage(
            model=next(iter(out.get("modelUsage", {})), self.model),
            input_tokens=usage.get("input_tokens", 0)
            + usage.get("cache_read_input_tokens", 0)
            + usage.get("cache_creation_input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
        )
