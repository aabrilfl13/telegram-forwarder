from pathlib import Path

from forwarding.domain.entities import Route
from forwarding.infrastructure.routes_file import JsoncRouteFile


def test_reads_jsonc_with_comments_and_trailing_commas(tmp_path: Path):
    f = tmp_path / "m.jsonc"
    f.write_text("""{"thread_mapping": {
        // general
        "1": {"dest": 10, "enabled": true},
        "5": {"dest": 50, "populate": true},
    }}""")
    routes = JsoncRouteFile(f)
    assert routes.get(1) == Route(1, 10, enabled=True)
    assert routes.get(5) == Route(5, 50, populate=True)
    assert routes.get(9) is None
    assert len(routes.all()) == 2
