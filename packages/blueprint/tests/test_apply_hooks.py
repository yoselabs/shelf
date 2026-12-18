"""One git hook tool, prek (owner decision 2026-12-18): a foreign tool or a core.hooksPath is a failing row with a fix `apply` runs."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import apply, hook_config
from blueprint.model import Verdict
from blueprint.runner import run_audit

from packages.blueprint.tests.gate_support import prek_hook

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "tools.prek-only"
_HOOKS = "gate.hooks-installed"


def _verdict(repo: Repo, row_id: str) -> Verdict:
    return next(r.verdict for r in run_audit(repo.root, env=repo.env).rows if r.id == row_id)


def _husky(repo: Repo) -> None:
    repo.write(
        "package.json", json.dumps({"engines": {"node": ">=24"}, "packageManager": "pnpm@10.0.0", "devDependencies": {"husky": "9.0.0"}})
    )
    repo.write(".husky/pre-commit", "pnpm test\n")


class _Runner:
    """Records each command; runs the git ones for real, pretends the rest (pnpm, prek) worked."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> int:
        self.calls.append(argv)
        return subprocess.run(argv, cwd=cwd, check=False).returncode if argv[0] == "git" else 0


@pytest.mark.parametrize(
    ("name", "files"),
    [
        ("husky", {".husky/pre-commit": "x\n"}),
        ("lefthook", {"lefthook.yml": "pre-commit: {}\n"}),
        ("simple-git-hooks", {".simple-git-hooks.json": "{}\n"}),
        ("a hooks directory", {".githooks/pre-commit": "x\n"}),
    ],
)
def test_a_foreign_hook_tool_fails_by_name_with_the_replace_fix(repo: Repo, name: str, files: dict[str, str]) -> None:
    for rel, text in files.items():
        repo.write(rel, text)
    row = next(r for r in run_audit(repo.root, env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.FAILING
    assert f"you use {name}" in row.evidence
    assert "prek install" in row.remediation


def test_a_pre_commit_dependency_fails(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\ndependencies = ["pre-commit>=3"]\n')
    assert _verdict(repo, _ROW) is Verdict.FAILING


def test_the_fix_removes_a_python_pre_commit_dependency_with_uv_at_its_place(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        '[project]\nname = "x"\nversion = "0"\ndependencies = ["pre-commit>=3"]\n[dependency-groups]\ndev = ["pre_commit"]\n',
    )
    shown = apply.apply(repo.root, _ROW, yes=False, runner=_Runner(), env=repo.env)
    assert "run: uv remove pre-commit" in shown.diff
    assert "run: uv remove --group dev pre-commit" in shown.diff


def test_a_python_dependency_in_a_nested_project_is_removed_in_its_folder(repo: Repo) -> None:
    repo.write("svc/pyproject.toml", '[project]\nname = "x"\nversion = "0"\n[dependency-groups]\ndev = ["pre-commit"]\n')
    shown = apply.apply(repo.root, _ROW, yes=False, runner=_Runner(), env=repo.env)
    assert "run: uv remove --directory svc --group dev pre-commit" in shown.diff


def test_a_repo_already_on_prek_is_untouched(repo: Repo) -> None:
    repo.write(hook_config.MOVED, hook_config.RECIPE.read_text(encoding="utf-8"))
    prek_hook(repo)
    assert _verdict(repo, _ROW) is Verdict.PASSING
    shown = apply.apply(repo.root, _ROW, yes=True, runner=_Runner(), env=repo.env)
    assert shown.applied is False


def test_the_plan_shows_removals_the_config_and_the_install_and_dry_run_writes_nothing(repo: Repo) -> None:
    _husky(repo)
    runner = _Runner()
    shown = apply.apply(repo.root, _ROW, yes=False, runner=runner, env=repo.env)
    assert "run: pnpm remove husky" in shown.diff
    assert f"run: {hook_config.MOVED_INSTALL}" in shown.diff
    assert "delete: .husky/pre-commit" in shown.diff
    assert f"create: {hook_config.MOVED}" in shown.diff
    assert runner.calls == []
    assert (repo.root / ".husky/pre-commit").exists()


def test_apply_replaces_the_tool_with_prek_hooks(repo: Repo) -> None:
    _husky(repo)
    runner = _Runner()
    done = apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env)
    assert done.applied is True
    assert not (repo.root / ".husky/pre-commit").exists()
    assert (repo.root / hook_config.MOVED).is_file()
    assert runner.calls[-1] == ["prek", "install", "-c", hook_config.MOVED]


def test_an_existing_hook_config_is_kept(repo: Repo) -> None:
    repo.write("lefthook.yml", "pre-commit: {}\n")
    repo.write(hook_config.MOVED, "repos: []\n")
    shown = apply.apply(repo.root, _ROW, yes=False, runner=_Runner(), env=repo.env)
    assert f"create: {hook_config.MOVED}" not in shown.diff


def test_a_hooks_path_in_the_repo_config_gets_an_unset_fix_at_its_scope(repo: Repo) -> None:
    prek_hook(repo)
    repo.git("config", "core.hooksPath", ".husky/_")
    row = next(r for r in run_audit(repo.root, env=repo.env).rows if r.id == _HOOKS)
    assert row.verdict is Verdict.FAILING
    assert "git config --local --unset core.hooksPath" in row.remediation
    shown = apply.apply(repo.root, _HOOKS, yes=False, runner=_Runner(), env=repo.env)
    assert "run: git config --local --unset core.hooksPath" in shown.diff


def test_apply_unsets_the_hooks_path(repo: Repo) -> None:
    prek_hook(repo)
    repo.git("config", "core.hooksPath", ".husky/_")
    done = apply.apply(repo.root, _HOOKS, yes=True, runner=_Runner(), env=repo.env)
    assert done.applied is True
    held = subprocess.run(["git", "config", "--get", "core.hooksPath"], cwd=repo.root, check=False, capture_output=True, text=True)
    assert held.stdout.strip() == ""
