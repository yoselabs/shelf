"""hooks.entry-is-the-recipe: an equivalent flag order is the recipe's entry; a differing entry is restored by the row's fix."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import apply, hook_config
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "hooks.entry-is-the-recipe"
_BLUEPRINT_HOOK = "uv run --project backend --frozen blueprint gate hook"
_GATE = "uv run --project backend --frozen python -m gate_runner pre-push --gate check -- uv run --project backend --frozen just check"
_CONFIG = """\
repos:
- repo: local
  hooks:
  - id: blueprint-hook
    name: staged files
    # a comment between the keys
    entry: {hook}
    language: system
    always_run: true
    pass_filenames: false
    stages: [pre-commit]
  - id: mine
    name: mine
    entry: uv run my-lint
    language: system
    stages: [pre-commit]
  - id: gate
    name: just check
    entry: {gate}
    language: system
    always_run: true
    pass_filenames: false
    stages: [pre-push]
"""


def _arrange(repo: Repo, *, hook: str, gate: str) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "x"\nversion = "0"\n')
    repo.write(hook_config.MOVED, _CONFIG.format(hook=hook, gate=gate))
    repo.commit()


def _row(repo: Repo):
    return next(r for r in run_audit(repo.root, env=repo.env).rows if r.id == _ROW)


def test_the_same_uv_flags_in_another_order_are_the_recipes_entry(repo: Repo) -> None:
    _arrange(repo, hook="uv run --frozen --project backend blueprint gate hook", gate=_GATE)
    assert _row(repo).verdict is Verdict.PASSING


def test_an_entry_that_runs_something_else_is_still_drift(repo: Repo) -> None:
    _arrange(repo, hook=_BLUEPRINT_HOOK, gate="uv run --project backend python -m gate_runner pre-push --gate check -- just check")
    assert _row(repo).verdict is Verdict.FAILING


def test_the_recipes_gate_entry_runs_both_uv_runs_from_the_lock() -> None:
    assert _GATE.count("--frozen") == 2


def test_an_entry_without_the_recipes_frozen_is_drift_and_the_fix_writes_it_back(repo: Repo) -> None:
    # A gate that runs without --frozen can rewrite the consumer's lock at a push: the recipe's --frozen is not optional.
    unlocked = _GATE.replace(" --frozen", "")
    _arrange(repo, hook=_BLUEPRINT_HOOK, gate=unlocked)
    assert _row(repo).verdict is Verdict.FAILING
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    assert f"entry: {_GATE}\n" in (repo.root / hook_config.MOVED).read_text(encoding="utf-8")


def test_the_fix_writes_the_recipes_entries_and_only_those_lines(repo: Repo) -> None:
    _arrange(
        repo,
        hook="uv run blueprint gate hook",
        gate="uv run --frozen --project backend python -m gate_runner pre-push --gate check -- just check",
    )
    before = (repo.root / hook_config.MOVED).read_text(encoding="utf-8")
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied
    after = (repo.root / hook_config.MOVED).read_text(encoding="utf-8")
    assert after == before.replace("entry: uv run blueprint gate hook", f"entry: {_BLUEPRINT_HOOK}").replace(
        "entry: uv run --frozen --project backend python -m gate_runner pre-push --gate check -- just check", f"entry: {_GATE}"
    )
    assert _row(repo).verdict is Verdict.PASSING
    assert not apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied  # a second apply writes nothing
