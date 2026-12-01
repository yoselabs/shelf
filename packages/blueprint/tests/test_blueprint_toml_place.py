"""Where the repo's `blueprint.toml` lives: `.config/` first, then `docs/blueprint/`, then the root (shelf-y1cx, ADR 0035)."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.profile import load_state
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.blueprint-toml-in-config"
_TODAY = date(2026, 12, 1)
_SETTINGS = "[settings]\nclean-clone-seconds = 60\n"


def _row(repo: Repo):
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=_TODAY).rows}[_ROW]


def test_the_config_folder_file_is_read(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", _SETTINGS)
    state = load_state(repo.root, _TODAY)
    assert state.settings == {"clean-clone-seconds": 60}
    assert state.problems == ()


def test_the_docs_folder_file_is_still_read(repo: Repo) -> None:
    repo.write("docs/blueprint/blueprint.toml", _SETTINGS)
    assert load_state(repo.root, _TODAY).settings == {"clean-clone-seconds": 60}


def test_the_root_file_is_still_read(repo: Repo) -> None:
    repo.write("blueprint.toml", _SETTINGS)
    assert load_state(repo.root, _TODAY).settings == {"clean-clone-seconds": 60}


def test_two_places_is_a_problem_that_names_the_move_to_config(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    repo.write("docs/blueprint/blueprint.toml", "")
    problems = load_state(repo.root, _TODAY).problems
    assert any("merge docs/blueprint/blueprint.toml into .config/blueprint.toml" in p for p in problems), problems


def test_root_and_config_together_is_a_problem(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    repo.write("blueprint.toml", "")
    assert any("blueprint.toml" in p and "both exist" in p for p in load_state(repo.root, _TODAY).problems)


def test_a_waiver_in_the_config_file_is_judged(repo: Repo) -> None:
    repo.write(
        ".config/blueprint.toml",
        '[[tool.blueprint.waivers]]\nid = "scratch.red"\nreason = "r"\nsince = "2026-12-01"\nuntil = "2026-12-31"\n',
    )
    assert [w.id for w in load_state(repo.root, _TODAY).waivers] == ["scratch.red"]


def test_a_repo_with_the_file_in_config_passes_the_row(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_without_the_file_passes_the_row(repo: Repo) -> None:
    assert _row(repo).verdict is Verdict.PASSING


def test_a_root_file_fails_the_row_with_the_move(repo: Repo) -> None:
    repo.write("blueprint.toml", "")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "git mv blueprint.toml .config/blueprint.toml" in row.remediation
