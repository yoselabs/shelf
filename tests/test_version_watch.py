"""tools/version_watch/version_watch.py (shelf-only): which releases of the pinned tools are newer than the pins, from canned payloads."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "version_watch" / "version_watch.py"

_spec = importlib.util.spec_from_file_location("version_watch", SCRIPT)
assert _spec is not None
assert _spec.loader is not None
vw = importlib.util.module_from_spec(_spec)
sys.modules["version_watch"] = vw
_spec.loader.exec_module(vw)


def _pypi(releases: dict[str, bool], urls: dict[str, str] | None = None) -> dict[str, object]:
    """A PyPI JSON payload: version -> yanked."""
    return {
        "info": {"project_urls": urls or {}, "package_url": "https://pypi.org/project/x/"},
        "releases": {v: [{"yanked": yanked}] for v, yanked in releases.items()},
    }


def test_pypi_latest_skips_yanked_and_keeps_a_newer_pre_release_apart() -> None:
    payload = _pypi({"1.4.0": False, "1.5.0": False, "1.5.1": True, "1.6.0rc1": False})
    assert vw.pypi_latest(payload) == ("1.5.0", "1.6.0rc1")


def test_pypi_pre_release_older_than_stable_is_not_reported() -> None:
    assert vw.pypi_latest(_pypi({"2.0.0": False, "2.1.0b1": False, "1.9.0rc1": False})) == ("2.0.0", "2.1.0b1")
    assert vw.pypi_latest(_pypi({"2.0.0": False, "1.9.0rc1": False})) == ("2.0.0", None)


def test_pypi_versions_compare_by_number_not_by_text() -> None:
    assert vw.pypi_latest(_pypi({"0.9.0": False, "0.10.0": False}))[0] == "0.10.0"


def test_github_latest_skips_drafts_and_strips_the_v() -> None:
    releases = [
        {"tag_name": "v1.6.0-rc.1", "prerelease": True, "draft": False, "html_url": "u3"},
        {"tag_name": "v1.5.0", "prerelease": False, "draft": False, "html_url": "u2"},
        {"tag_name": "v1.9.9", "prerelease": False, "draft": True, "html_url": "ux"},
    ]
    assert vw.github_latest(releases) == ("1.5.0", "1.6.0-rc.1", "u2")


def test_changelog_link_prefers_a_changelog_named_project_url() -> None:
    urls = {"Homepage": "https://h", "Release Notes": "https://r", "Source": "https://s"}
    assert vw.changelog_link(_pypi({"1.0": False}, urls)) == "https://r"
    assert vw.changelog_link(_pypi({"1.0": False}, {"Source": "https://s"})) == "https://pypi.org/project/x/"


def test_dev_pins_come_from_the_dev_group_and_the_lock(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[dependency-groups]\ndev = ["ruff>=0.17,<1  ", "pytest-cov>=6,<8", "any-llm[agent]", "ruff>=0.17"]\n', encoding="utf-8"
    )
    (tmp_path / "uv.lock").write_text(
        '[[package]]\nname = "ruff"\nversion = "0.17.6"\n[[package]]\nname = "pytest-cov"\nversion = "7.0.0"\n'
        '[[package]]\nname = "any-llm"\nversion = "0.2.0"\nsource = { editable = "x" }\n',
        encoding="utf-8",
    )
    assert vw.python_pins(tmp_path) == {"pytest-cov": "7.0.0", "ruff": "0.17.6"}


def test_mise_pins_read_plain_and_table_forms(tmp_path: Path) -> None:
    (tmp_path / "mise.toml").write_text(
        '[tools]\nuv = "0.13.0"\n"github:gastownhall/beads" = { version = "1.3.1", bin = "bd" }\n', encoding="utf-8"
    )
    assert vw.mise_pins(tmp_path / "mise.toml") == {"uv": "0.13.0", "github:gastownhall/beads": "1.3.1"}


class _Canned:
    def __init__(self, payloads: dict[str, object]) -> None:
        self.payloads = payloads
        self.asked: list[str] = []

    def get_json(self, url: str) -> object:
        self.asked.append(url)
        if url not in self.payloads:
            offline = "offline"
            raise OSError(offline)
        return self.payloads[url]


def test_rows_say_current_behind_or_unreachable() -> None:
    fetch = _Canned(
        {
            "https://pypi.org/pypi/ruff/json": _pypi({"0.17.6": False, "0.18.0": False, "0.19.0a1": False}),
            "https://pypi.org/pypi/pytest/json": _pypi({"9.2.0": False}),
        }
    )
    rows = vw.build_rows(fetch, {"ruff": "0.17.6", "pytest": "9.2.0", "gone": "1.0"}, {})
    by = {r.name: r for r in rows}
    assert (by["ruff"].status, by["ruff"].stable, by["ruff"].pre) == ("behind", "0.18.0", "0.19.0a1")
    assert by["pytest"].status == "current"
    assert by["gone"].status == "unreachable"


def test_a_mise_tool_is_looked_up_on_github_releases() -> None:
    fetch = _Canned(
        {
            "https://api.github.com/repos/j178/prek/releases?per_page=30": [
                {"tag_name": "v0.6.1", "prerelease": False, "draft": False, "html_url": "https://g/prek"}
            ]
        }
    )
    (row,) = vw.build_rows(fetch, {}, {"prek": "0.5.5"})
    assert (row.status, row.stable, row.link) == ("behind", "0.6.1", "https://g/prek")


def test_markdown_lists_only_what_needs_a_look_json_lists_all() -> None:
    rows = [
        vw.Row("a", "1", "1", None, "current", "l"),
        vw.Row("b", "1", "2", "3b1", "behind", "lb"),
        vw.Row("c", "1", None, None, "unreachable", "lc"),
    ]
    text = vw.render_markdown(rows)
    assert "| b | 1 | 2 | 3b1 |" in text
    assert "| a |" not in text
    assert "1 of 3 current" in text
    assert [r["name"] for r in json.loads(vw.render_json(rows))] == ["a", "b", "c"]


def test_help_exits_zero() -> None:
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--help"], capture_output=True, text=True, check=False)
    assert done.returncode == 0
    assert "release" in done.stdout
