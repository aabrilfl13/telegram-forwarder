import json
import re
from pathlib import Path


def read_jsonc(path: Path):
    """JSON with `//` comments and trailing commas, as the hand-edited config files use."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"//.*", "", text)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    return json.loads(text)
