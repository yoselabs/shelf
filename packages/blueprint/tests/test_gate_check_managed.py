"""gate.check-managed: `just check` is blueprint's; a hand-written one fails, and the Plan's fix swaps in the rendered gate."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from blueprint import apply, render, status
from blueprint.concerns.gate import gate_check_managed
from blueprint.concerns.gate.gate_recipes import declared_names
from blueprint.model import Verdict
from blueprint.runner import run
from hypothesis import given, settings
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "gate.check-managed"
_PYPROJECT = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
# What iorlas-delegate had: a python-uv core, a node console and shell scripts, one hand-written gate over all three.
_DELEGATE = """\
set shell := ["bash", "-euo", "pipefail", "-c"]

# the gate, by hand
[group('gate')]
check: lint console-test shell-lint
    uv run pytest

lint:
    uv run ruff check

console-test:
    pnpm --dir console test

shell-lint:
    shellcheck scripts/*.sh

release-notes:
    echo notes
"""


def _delegate(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    repo.write("console/package.json", '{"name":"console","scripts":{"test":"vitest run"},"devDependencies":{"vitest":"1"}}')
    repo.write("console/pnpm-lock.yaml", "")
    repo.write("scripts/run.sh", "#!/bin/sh\ntrue\n")
    repo.write("justfile", _DELEGATE)


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = next(r for r in run(repo.root, concern="gate", env=repo.env).rows if r.id == _ROW)
    return row.verdict, row.evidence


def test_a_hand_written_check_recipe_fails_naming_the_file(repo: Repo) -> None:
    _delegate(repo)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "justfile" in evidence


def test_the_steps_only_the_hand_written_check_ran_are_named_so_they_get_a_home(repo: Repo) -> None:
    _delegate(repo)
    _, evidence = _row(repo)
    for own in ("console-test", "shell-lint"):
        assert own in evidence
    assert "release-notes" not in evidence


def test_a_declared_override_does_not_excuse_it(repo: Repo) -> None:
    _delegate(repo)
    repo.write(".config/blueprint.toml", f'[[override]]\nid = "{_ROW}"\nscope = "check"\nreason = "we like it"\nexpires = 2099-01-01\n')
    assert _row(repo)[0] is Verdict.FAILING


def test_a_check_in_an_imported_file_of_the_repo_fails_too(repo: Repo) -> None:
    _delegate(repo)
    repo.write("gate.just", "check:\n    true\n")
    repo.write("justfile", "import 'gate.just'\n")
    assert _row(repo)[0] is Verdict.FAILING


def test_the_gate_the_repo_renders_for_itself_passes_and_check_all_or_check_extra_are_not_check(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "version = 1\n")
    repo.write("justfile", "check-extra: lint\n    true\n\ncheck-all-notes:\n    true\n")
    render.write(repo.root)
    assert _row(repo)[0] is Verdict.PASSING


def test_no_justfile_is_the_one_command_rows_to_report(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    assert _row(repo)[0] is Verdict.NOT_APPLICABLE


def test_the_shadowing_row_leaves_check_to_this_row(repo: Repo) -> None:
    _delegate(repo)
    render.write(repo.root)
    (repo.root / "justfile").write_text((repo.root / "justfile").read_text() + "\ncheck:\n    true\n")
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert rows[_ROW].verdict is Verdict.FAILING
    assert not re.search(r"(?<![-\w])check(?![-\w])", rows["gate.recipe-shadowing"].evidence)


def test_the_fix_shows_the_swap_as_a_diff_and_writes_nothing_without_the_yes(repo: Repo) -> None:
    _delegate(repo)
    before = (repo.root / "justfile").read_text()
    shown = apply.apply(repo.root, _ROW, yes=False, env=repo.env)
    assert shown.applied is False
    assert "-check: lint console-test shell-lint" in shown.diff
    assert "create: .config/blueprint/base.just" in shown.diff
    assert "+import '.config/blueprint/base.just'" in shown.diff
    assert (repo.root / "justfile").read_text() == before
    assert not (repo.root / ".config/blueprint/base.just").exists()


def test_applying_the_fix_leaves_the_rendered_check_and_the_repos_other_recipes(repo: Repo) -> None:
    _delegate(repo)
    done = apply.apply(repo.root, _ROW, yes=True, env=repo.env)
    assert done.applied is True
    own = (repo.root / "justfile").read_text()
    assert "check:" not in own
    for kept in ("lint:", "console-test:", "shell-lint:", "release-notes:", 'set shell := ["bash"'):
        assert kept in own
    assert "gate-start" in (repo.root / ".config/blueprint/base.just").read_text()
    assert _row(repo)[0] is Verdict.PASSING
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied is False


def test_the_fix_is_in_the_plan_and_its_diff_is_in_the_digest(repo: Repo) -> None:
    _delegate(repo)
    plan = status.build(repo.root, repo.env, run(repo.root, env=repo.env))
    assert any(step.startswith(f"fix {_ROW} [") for step in plan.writes)
    assert "check: lint console-test shell-lint" in status.text(plan)
    repo.write("justfile", _DELEGATE.replace("shell-lint\n", "shell-lint release-notes\n"))
    assert plan.digest != status.build(repo.root, repo.env, run(repo.root, env=repo.env)).digest


@pytest.mark.parametrize("stack", ["python-uv", "node", "shell"])
def test_each_stack_alone_migrates_to_a_passing_row(repo: Repo, stack: str) -> None:
    if stack == "python-uv":
        repo.write("pyproject.toml", _PYPROJECT)
        repo.write("uv.lock", "version = 1\n")
    elif stack == "node":
        repo.write("package.json", '{"name":"web","scripts":{"test":"vitest run"},"devDependencies":{"vitest":"1"}}')
        repo.write("pnpm-lock.yaml", "")
    else:
        repo.write("scripts/run.sh", "#!/bin/sh\ntrue\n")
    repo.write("justfile", "check:\n    true\n")
    assert _row(repo)[0] is Verdict.FAILING
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied is True
    assert _row(repo)[0] is Verdict.PASSING


_LINES = st.sampled_from(
    [
        "check:",
        "check: lint",
        "@check x:",
        "[group('gate')]",
        "# note",
        "",
        "    body",
        "\tbody",
        "lint:",
        "check-extra:",
        "set x := '1'",
        "check-all:",
    ]
)


@settings(derandomize=True, max_examples=200)
@given(st.lists(_LINES, max_size=14))
def test_without_check_drops_every_check_recipe_and_is_idempotent(lines: list[str]) -> None:
    once = gate_check_managed.without_check("\n".join(lines))
    assert "check" not in declared_names(once)
    assert gate_check_managed.without_check(once) == once
