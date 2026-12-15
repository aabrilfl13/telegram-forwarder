import json
from pathlib import Path

TEMPLATE = Path(__file__).parent / "templates" / "report.html"


def render_page(data: dict) -> str:
    """The report page with `data` (from `DailySummaries.report`) inlined for its script."""
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")  # keep the <script> block closed
    return TEMPLATE.read_text().replace("/*DATA*/", payload)
