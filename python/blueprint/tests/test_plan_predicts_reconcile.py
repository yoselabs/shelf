from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint.runner import run_audit
from blueprint.testing import run_cli

from blueprint import predicted, status

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from blueprint.audit_memory import Answers
    from blueprint.tally import Run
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


@pytest.mark.slow(budget=45, reason="a release run on a busy box measured 21 s on the clock")
@pytest.mark.long
def test_the_first_plan_lists_the_rows_the_second_plan_will(repo: Repo) -> None:
    _legacy(repo)
    before = _tree(repo.root)
    found = _build(repo)
    first = {(row.id, row.verdict.name) for row in found.run.rows}
    run_cli(["--repo", str(repo.root)], cwd=repo.root)
    assert _tree(repo.root) == before
    assert status.apply(repo.root, repo.env, found.digest) in {0, 1}
    assert _rows(repo) == first


@pytest.mark.long
def test_a_blocked_part_stays_blocked_and_is_judged_as_it_is(repo: Repo) -> None:
    _legacy(repo, committed=False)
    found = _build(repo)
    assert any(line.lstrip().startswith(_PARTS[0]) and "reconcile then render" in line for line in found.drift)
    assert "Next: blocked" in status.text(found)
    assert (repo.root / _PARTS[0]).read_text() == _LEGACY


@pytest.mark.long
def test_the_plans_copy_is_judged_as_trusted_as_the_repo(repo: Repo) -> None:
    _legacy(repo)
    repo.write(".config/mise.toml", "[tools]\n")
    repo.commit()
    repo.fake_tool(repo.bin_dir / "mise", f"{repo.root}/.config/mise.toml: trusted")
    seen: list[tuple[Path, str]] = []

    def judge_at(at: Path, env: Mapping[str, str], memory: Answers | None) -> Run:
        seen.append((at, env.get("MISE_TRUSTED_CONFIG_PATHS", "")))
        return run_audit(at, env=dict(env), memory=memory)

    predicted.judge(repo.root, repo.env, frozenset(), (), judge_at)
    assert seen
    assert all(str(at.resolve()) in trusted for at, trusted in seen)
