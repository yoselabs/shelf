"""The first plan lists the rows the second plan will (shelf-nbmm.141): it judges the repo as the plan would leave it."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from blueprint import status
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_LEGACY = "check:\n    echo the old hand-copied base\n"
_PARTS = (".config/blueprint/base.just", ".config/blueprint/shell.just")


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _rows(repo: Repo) -> set[tuple[str, str]]:
    found = status.judged(repo.root, repo.env, audit=False, concern=None)
    return {(row.id, row.verdict.name) for row in found.run.rows}


def _build(repo: Repo) -> status.Status:
    planned = status.judged(repo.root, repo.env, audit=False, concern=None)
    return status.build(repo.root, repo.env, planned.run, planned.fixable)


def _legacy(repo: Repo, *, committed: bool = True) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    for part in _PARTS:
        repo.write(part, _LEGACY)
    if committed:
        repo.commit()


def _apply(repo: Repo) -> None:
    digest = _build(repo).digest
    assert status.apply(repo.root, repo.env, digest) in {0, 1}


def test_the_first_plan_lists_the_rows_the_second_plan_will(repo: Repo) -> None:
    _legacy(repo)
    first = _rows(repo)
    _apply(repo)
    assert _rows(repo) == first


def test_planning_leaves_the_live_checkout_byte_identical(repo: Repo) -> None:
    _legacy(repo)
    before = _tree(repo.root)
    _rows(repo)
    run_cli(["--repo", str(repo.root)], cwd=repo.root)
    assert _tree(repo.root) == before


def test_a_blocked_part_stays_blocked_and_is_judged_as_it_is(repo: Repo) -> None:
    _legacy(repo, committed=False)
    found = _build(repo)
    assert any(line.lstrip().startswith(_PARTS[0]) and "reconcile then render" in line for line in found.drift)
    assert "Next: blocked" in status.text(found)
    assert (repo.root / _PARTS[0]).read_text() == _LEGACY
