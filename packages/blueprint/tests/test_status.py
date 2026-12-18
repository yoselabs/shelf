"""Bare `blueprint` (shelf-nbmm.117, design docs/missions/blueprint-next/cli-design.md): the state, what was detected, what `apply` would
write, how much did not run, and the next command. It writes nothing."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
from blueprint import status
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
SECTIONS = ("State", "Detected", "Plan", "Not run", "Next")


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git/" not in p.as_posix()
    }


def _build(repo: Repo) -> status.Status:
    return status.build(repo.root, repo.env, run(repo.root, env=repo.env))


def _python(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.commit()


@pytest.mark.parametrize(
    ("has_state", "writes", "drift", "expected"),
    [
        (False, [], [], "new"),
        (False, ["x"], ["y"], "new"),
        (True, [], [], "current"),
        (True, ["x"], [], "stale"),
        (True, [], ["y"], "stale"),
    ],
)
def test_the_state_follows_the_config_the_writes_and_the_drift(
    *, has_state: bool, writes: list[str], drift: list[str], expected: str
) -> None:
    assert status.classify(has_state=has_state, writes=writes, drift=drift) == expected


def test_a_repo_with_no_blueprint_config_is_new_and_the_sections_come_in_order(repo: Repo) -> None:
    _python(repo)
    out = run_cli(["--repo", str(repo.root)]).stdout
    positions = [out.index(f"{name}:") for name in SECTIONS]
    assert positions == sorted(positions)
    assert "State: new" in out
    assert "python-uv" in out  # what it detected, before anything is approved
    assert "pyproject.toml" in out


def test_it_writes_nothing(repo: Repo) -> None:
    _python(repo)
    before = _tree(repo.root)
    run_cli(["--repo", str(repo.root)])
    assert _tree(repo.root) == before


def test_a_repo_with_config_and_missing_parts_is_stale_and_names_what_would_be_written(repo: Repo) -> None:
    _python(repo)
    repo.write(".config/blueprint.toml", "")
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert "State: stale" in out
    assert "justfile parts" in out


def test_the_digest_is_stable_and_follows_the_plan(repo: Repo) -> None:
    _python(repo)
    first = _build(repo)
    assert _build(repo).digest == first.digest
    assert len(first.digest) == 12
    repo.write(".config/blueprint.toml", "")
    assert _build(repo).digest != first.digest


def test_the_not_run_line_says_how_many_did_not_run(repo: Repo) -> None:
    _python(repo)
    out = run_cli(["--repo", str(repo.root)]).stdout
    line = next(line for line in out.splitlines() if line.startswith("Not run:"))
    assert "pass" in line
    assert "fail" in line
    assert "audit-only" in line


def test_the_next_line_names_a_command_or_says_nothing_to_do(repo: Repo) -> None:
    _python(repo)
    out = run_cli(["--repo", str(repo.root)]).stdout
    assert "Next: " in out
