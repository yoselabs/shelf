"""tools/stale_pins/stale_pins.py (shelf-only): floors more than one minor behind PyPI, from a fake fetcher."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "stale_pins" / "stale_pins.py"

_spec = importlib.util.spec_from_file_location("stale_pins", SCRIPT)
assert _spec is not None
assert _spec.loader is not None
sp = importlib.util.module_from_spec(_spec)
sys.modules["stale_pins"] = sp
_spec.loader.exec_module(sp)


def _pypi(*versions: str) -> dict[str, object]:
    return {
        "info": {"project_urls": {}, "package_url": "https://pypi.org/project/x/"},
        "releases": {v: [{"yanked": False}] for v in versions},
    }


class FakeFetcher:
    def __init__(self, payloads: dict[str, dict[str, object]]) -> None:
        self.payloads = payloads
        self.asked: list[str] = []

    def get_json(self, url: str) -> object:
        self.asked.append(url)
        if url not in self.payloads:
            offline = "offline"
            raise OSError(offline)
        return self.payloads[url]


def _url(name: str) -> str:
    return f"https://pypi.org/pypi/{name}/json"


def test_minor_gap_counts_only_beyond_one_minor_or_a_new_major() -> None:
    assert sp.minors_behind("0.17.6", "0.17.9") == 0
    assert sp.minors_behind("0.17.6", "0.18.0") == 1
    assert sp.minors_behind("0.17.6", "0.20.1") == 3
    assert sp.minors_behind("1.9.0", "2.0.0") == sp.MAJOR_BEHIND
    assert sp.minors_behind("2.0.0", "1.9.0") == 0


def test_stale_lists_only_tools_more_than_one_minor_behind() -> None:
    fetch = FakeFetcher({_url("ruff"): _pypi("0.17.6", "0.20.0"), _url("pytest"): _pypi("9.0.1", "9.1.0")})
    rows = sp.check([("ruff", "0.17.6"), ("pytest", "9.0.1")], fetch)
    assert [(r.name, r.stale) for r in rows] == [("ruff", True), ("pytest", False)]
    assert fetch.asked == [_url("ruff"), _url("pytest")]


def test_an_unreachable_registry_is_reported_not_stale_and_not_a_crash() -> None:
    rows = sp.check([("ruff", "0.17.6")], FakeFetcher({}))
    assert rows[0].latest is None
    assert rows[0].stale is False
    assert "unreachable" in sp.render(rows)


def test_report_names_the_floors_to_move_and_ignores_pre_releases() -> None:
    rows = sp.check([("ruff", "0.17.6")], FakeFetcher({_url("ruff"): _pypi("0.17.6", "0.19.2", "0.21.0rc1")}))
    text = sp.render(rows)
    assert "| ruff | 0.17.6 | 0.19.2 | 2 |" in text
    assert "0.21.0rc1" not in text


def test_main_writes_the_report_file_from_the_tool_versions_toml(tmp_path: Path) -> None:
    floors = tmp_path / "tool_versions.toml"
    floors.write_text('[[tool]]\nname = "ruff"\nversion = "0.17.6"\n', encoding="utf-8")
    out = tmp_path / "stale-pins.md"
    code = sp.main(["--floors", str(floors), "--out", str(out)], FakeFetcher({_url("ruff"): _pypi("0.17.6", "0.20.0")}))
    assert code == 0
    assert "ruff" in out.read_text(encoding="utf-8")
