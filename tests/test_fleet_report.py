"""tools/fleet_report/fleet_report.py (shelf-only): pin lag, exceptions and CI per blueprint consumer, from files in tmp repos."""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "fleet_report" / "fleet_report.py"

_spec = importlib.util.spec_from_file_location("fleet_report", SCRIPT)
assert _spec is not None
assert _spec.loader is not None
fr = importlib.util.module_from_spec(_spec)
sys.modules["fleet_report"] = fr
_spec.loader.exec_module(fr)

TODAY = date(2026, 12, 10)
TAGS = [f"blueprint-v0.{n}.0" for n in (40, 41, 42, 43)] + ["blueprint-v0.9.0", "any-llm-v0.2.0"]


def _source(tag: str) -> str:
    return (
        "[tool.uv.sources]\n"
        f'blueprint = {{ git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint", tag = "{tag}" }}\n'
    )


def _repo(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    repo = tmp_path / name
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return repo


def _read(repo: Path) -> object:
    return fr.read_consumer(repo, TODAY, TAGS)


def test_pin_is_the_uv_source_tag_and_lag_counts_the_newer_blueprint_tags(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "ogy", {"pyproject.toml": _source("blueprint-v0.41.0")}))
    assert (c.pin, c.lag) == ("0.41.0", 2)


def test_lag_orders_by_number_not_text(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "old", {"pyproject.toml": _source("blueprint-v0.9.0")}))
    assert c.lag == 4


def test_a_pin_on_the_latest_tag_has_no_lag(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "ogy", {"pyproject.toml": _source("blueprint-v0.43.0")}))
    assert (c.pin, c.lag) == ("0.43.0", 0)


def test_pin_found_one_folder_down(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "a2kay", {"backend/pyproject.toml": _source("blueprint-v0.42.0")}))
    assert (c.pin, c.pin_file) == ("0.42.0", "backend/pyproject.toml")


def test_no_blueprint_source_is_unpinned_with_no_lag(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "a2web", {"pyproject.toml": "[project]\nname = 'x'\n", "Makefile": "all:\n"}))
    assert (c.pin, c.lag) == (None, None)


def test_a_repo_without_any_pyproject_is_unpinned(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "lifesim", {"justfile": "check:\n"}))
    assert (c.pin, c.lag) == (None, None)


def test_overrides_are_split_into_expired_expiring_open_ended_and_fine(tmp_path: Path) -> None:
    lines = {
        "a": "expires = 2026-12-01",
        "b": "expires = 2026-12-25",
        "c": "expires = 2027-04-12",
        "d": "",
        "e": 'adr = "docs/adr/0001.md"',
    }
    config = "\n".join(f'[[override]]\nid = "{i}"\nreason = "r"\ndecided_by = "owner"\n{extra}\n' for i, extra in lines.items())
    c = _read(_repo(tmp_path, "r", {".config/blueprint.toml": config}))
    assert (c.overrides, c.expired, c.expiring, c.open_ended) == (5, 1, 1, 1)


def test_pyproject_waivers_count_by_their_until_date(tmp_path: Path) -> None:
    waivers = (
        '[[tool.blueprint.waivers]]\nid = "x"\nreason = "r"\nsince = "2026-11-29"\nuntil = "2026-12-20"\n\n'
        '[[tool.blueprint.waivers]]\nid = "y"\nreason = "r"\nsince = "2026-11-29"\nuntil = "2027-02-20"\n'
    )
    c = _read(_repo(tmp_path, "homelab", {"pyproject.toml": _source("blueprint-v0.22.0") + waivers}))
    assert (c.waivers, c.expiring) == (2, 1)


@pytest.mark.parametrize(
    ("path", "legacy"),
    [(".config/blueprint.toml", False), ("docs/blueprint/blueprint.toml", True), ("blueprint.toml", True)],
)
def test_only_the_config_folder_is_the_current_config_location(tmp_path: Path, path: str, legacy: bool) -> None:
    c = _read(_repo(tmp_path, "r", {path: "[settings]\n"}))
    assert (c.config, c.legacy_config) == (path, legacy)


def test_no_config_file_reports_none(tmp_path: Path) -> None:
    c = _read(_repo(tmp_path, "r", {"justfile": "check:\n"}))
    assert (c.config, c.legacy_config, c.overrides) == (None, False, 0)


def test_ci_signal_is_workflow_files_and_a_makefile(tmp_path: Path) -> None:
    files = {".github/workflows/ci.yml": "on: push\n", ".github/workflows/gate.yaml": "on: push\n", "Makefile": "all:\n"}
    c = _read(_repo(tmp_path, "a2web", files))
    assert (c.workflows, c.makefile) == (2, True)


def test_report_lists_every_repo_and_says_how_many_sit_on_the_latest_tag(tmp_path: Path) -> None:
    repos = [
        _repo(tmp_path, "ogy", {"pyproject.toml": _source("blueprint-v0.43.0")}),
        _repo(tmp_path, "homelab", {"pyproject.toml": _source("blueprint-v0.40.0")}),
        _repo(tmp_path, "lifesim", {"justfile": "check:\n"}),
    ]
    text = fr.render_markdown([fr.read_consumer(r, TODAY, TAGS) for r in repos], "0.43.0")
    assert all(name in text for name in ("ogy", "homelab", "lifesim"))
    assert "1 of 3 repos are on the latest tag blueprint-v0.43.0" in text


def test_json_output_is_one_object_per_repo(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path, "ogy", {"pyproject.toml": _source("blueprint-v0.42.0")})
    assert fr.main(["--json", str(repo)], tags=TAGS, today=TODAY) == 0
    rows = json.loads(capsys.readouterr().out)
    assert [(r["name"], r["pin"], r["lag"]) for r in rows] == [("ogy", "0.42.0", 1)]


def test_help_exits_zero_and_an_unknown_flag_exits_two(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as helped:
        fr.main(["--help"], tags=TAGS, today=TODAY)
    assert helped.value.code == 0
    with pytest.raises(SystemExit) as refused:
        fr.main(["--nope"], tags=TAGS, today=TODAY)
    assert refused.value.code == 2
    capsys.readouterr()


def test_a_path_that_is_not_a_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as refused:
        fr.main([str(tmp_path / "missing")], tags=TAGS, today=TODAY)
    assert refused.value.code == 2
