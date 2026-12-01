"""`layout.no-stale-twin` (ADR 0035): an old-place file whose twin exists at the new place is a leftover."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "layout.no-stale-twin"


def _row(repo: Repo):
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")
    repo.write("tests/test_app.py", "")
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}[_ROW]


def test_a_repo_with_only_the_new_place_passes(repo: Repo) -> None:
    repo.write(".config/mise/locks/npm-dclint/package.json", "{}")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_not_yet_moved_is_not_a_twin(repo: Repo) -> None:
    repo.write(".mise/locks/npm-dclint/package.json", "{}")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_file_in_both_places_is_a_stale_twin(repo: Repo) -> None:
    repo.write(".mise/locks/npm-dclint/package.json", "{}")
    repo.write(".config/mise/locks/npm-dclint/package.json", "{}")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert ".mise/locks/npm-dclint/package.json" in row.evidence


def test_a_leftover_blueprint_part_beside_the_new_one_is_a_twin(repo: Repo) -> None:
    repo.write(".blueprint/base.just", "")
    repo.write(".config/blueprint/base.just", "")
    assert _row(repo).verdict is Verdict.FAILING
