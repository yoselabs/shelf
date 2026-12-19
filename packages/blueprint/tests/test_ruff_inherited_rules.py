"""A repo's ruff config may `extend` a shared base (shared-base pilot, shelf-nbmm.8): the rule judge reads the whole chain.

ruff merges `select` and `ignore` by replacement (the child's list wins) and `extend-select`/`extend-ignore` by addition.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BASE = '[lint]\nselect = ["A", "ASYNC", "B", "F", "PLW", "RUF"]\nignore = []\n'


def _row(repo: Repo, ruff_toml: str, base: str = _BASE) -> Verdict:
    repo.write("pyproject.toml", '[project]\nname = "x"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n\t@true\n")
    repo.write("ruff.toml", ruff_toml)
    repo.write("base/ruff.toml", base)
    repo.commit()
    rows = run(repo.root, concern="stack", env=repo.env).rows
    return next(r for r in rows if r.id == "stack.python-uv.ruff-rules-kept").verdict


def test_rules_the_base_selects_count_for_a_repo_that_only_extends_it(repo: Repo) -> None:
    assert _row(repo, 'extend = "base/ruff.toml"\n') is Verdict.PASSING


def test_an_extend_ignore_in_the_repo_that_drops_a_base_rule_is_caught(repo: Repo) -> None:
    assert _row(repo, 'extend = "base/ruff.toml"\n[lint]\nextend-ignore = ["B023"]\n') is Verdict.FAILING


def test_a_weakened_rule_in_the_base_itself_is_caught(repo: Repo) -> None:
    weak = '[lint]\nselect = ["A", "ASYNC", "B", "F", "PLW", "RUF"]\nignore = ["PLW0603"]\n'
    assert _row(repo, 'extend = "base/ruff.toml"\n', base=weak) is Verdict.FAILING


def test_a_child_select_replaces_the_base_select(repo: Repo) -> None:
    assert _row(repo, 'extend = "base/ruff.toml"\n[lint]\nselect = ["F"]\n') is Verdict.FAILING


def test_an_extend_select_adds_to_the_base_select(repo: Repo) -> None:
    base = '[lint]\nselect = ["A", "ASYNC", "B", "F", "RUF"]\n'
    assert _row(repo, 'extend = "base/ruff.toml"\n[lint]\nextend-select = ["PLW"]\n', base=base) is Verdict.PASSING
