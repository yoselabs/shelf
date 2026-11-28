"""ADR 0036: `project = "<folder>"` on a waiver or override scopes it to the rows of that project; no `project` stays repo-wide."""

from __future__ import annotations

import json
from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import Run, run

if TYPE_CHECKING:
    from blueprint.testing import Repo

TODAY = date(2026, 12, 1)
_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})


def _two_projects(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/package.json", _TS)


def _waiver(repo: Repo, wid: str, project: str | None, until: str = "2026-12-31") -> None:
    scope = f'project = "{project}"\n' if project is not None else ""
    repo.write(
        "blueprint.toml",
        f'[[tool.blueprint.waivers]]\nid = "{wid}"\n{scope}reason = "later"\nsince = "2026-12-01"\nuntil = "{until}"\n',
    )


def _stack(repo: Repo) -> Run:
    return run(repo.root, concern="stack", env=repo.env, today=TODAY)


def _row(result: Run, rid: str):
    return next(r for r in result.rows if r.id == rid)


def test_a_waiver_without_project_is_repo_wide_as_before(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.node.tests", None)
    assert _row(_stack(repo), "stack.node.tests").verdict is Verdict.PASSING


def test_a_waiver_with_its_project_waives_the_row_of_that_project(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.node.tests", "frontend")
    result = _stack(repo)
    assert _row(result, "stack.node.tests").verdict is Verdict.PASSING
    assert _row(result, "stack.node.tests").project == "frontend"
    assert result.problems == ()


def test_a_waiver_of_another_project_leaves_the_row_failing(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.node.tests", "backend")
    result = _stack(repo)
    assert _row(result, "stack.node.tests").verdict is Verdict.FAILING
    assert any("excuses nothing" in n and "frontend" in n for n in result.notices)


def test_an_unknown_project_is_a_problem_listing_the_valid_folders(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.node.tests", "web")
    problems = _stack(repo).problems
    assert any("'web'" in p and "not a project" in p and "backend, frontend" in p for p in problems)


def test_a_project_on_a_repo_wide_row_is_a_problem(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.edges", "backend")
    assert any("stack.edges" in p and "repo-wide" in p for p in _stack(repo).problems)


def test_a_waiver_with_project_still_needs_until_within_90_days(repo: Repo) -> None:
    _two_projects(repo)
    _waiver(repo, "stack.node.tests", "frontend", until="2027-12-31")
    result = _stack(repo)
    assert _row(result, "stack.node.tests").verdict is Verdict.FAILING
    assert any("more than 90 days" in p for p in result.problems)


def test_an_override_with_project_scopes_like_a_waiver(repo: Repo) -> None:
    _two_projects(repo)
    repo.write(
        "blueprint.toml",
        '[[override]]\nid = "stack.node.tests"\nproject = "frontend"\nreason = "later"\nexpires = 2026-12-31\ndecided_by = "owner"\n'
        '[[override]]\nid = "stack.python-uv.linter"\nproject = "frontend"\nreason = "later"\nexpires = 2026-12-31\ndecided_by = "owner"\n',
    )
    result = _stack(repo)
    assert _row(result, "stack.node.tests").verdict is Verdict.PASSING
    assert _row(result, "stack.python-uv.linter").verdict is Verdict.NOT_SET_UP


def test_an_override_naming_an_unknown_project_is_a_problem(repo: Repo) -> None:
    _two_projects(repo)
    repo.write(
        "blueprint.toml",
        '[[override]]\nid = "stack.node.tests"\nproject = "ui"\nreason = "later"\nexpires = 2026-12-31\ndecided_by = "owner"\n',
    )
    assert any("'ui'" in p and "backend, frontend" in p for p in _stack(repo).problems)


def test_a_single_project_repo_names_its_project_with_a_dot(repo: Repo) -> None:
    repo.write("package.json", _TS)
    _waiver(repo, "stack.node.tests", ".")
    result = _stack(repo)
    assert _row(result, "stack.node.tests").verdict is Verdict.PASSING
    assert result.problems == ()
