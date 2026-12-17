"""`layout.no-stray-tool-config` (ADR 0042): a tool's config for a stack the repo does not have is deprecated."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.runner import Row
    from blueprint.testing import Repo

_ROW = "layout.no-stray-tool-config"
_PYPROJECT = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _row(repo: Repo) -> Row:
    return {r.id: r for r in run(repo.root, concern="layout", env=repo.env, today=date(2026, 12, 1)).rows}[_ROW]


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/app/__init__.py", "")


def test_a_biome_config_in_a_python_only_repo_fails_naming_the_file_and_the_removal(repo: Repo) -> None:
    _python(repo)
    repo.write("biome.json", "{}")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "biome.json" in row.evidence
    assert "git rm biome.json" in row.remediation


def test_a_ruff_config_in_a_node_only_repo_fails(repo: Repo) -> None:
    repo.write("package.json", '{"name": "web"}')
    repo.write("ruff.toml", "line-length = 100\n")
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert "ruff.toml" in row.evidence


def test_each_config_beside_its_own_stack_passes(repo: Repo) -> None:
    _python(repo)
    repo.write("ruff.toml", "line-length = 100\n")
    repo.write("frontend/package.json", '{"name": "web"}')
    repo.write("frontend/biome.json", "{}")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_config_inside_a_fixtures_folder_is_not_the_repos_own(repo: Repo) -> None:
    _python(repo)
    repo.write("tests/fixtures/web/biome.json", "{}")
    assert _row(repo).verdict is Verdict.PASSING


def test_a_repo_with_no_stack_config_passes(repo: Repo) -> None:
    _python(repo)
    assert _row(repo).verdict is Verdict.PASSING
