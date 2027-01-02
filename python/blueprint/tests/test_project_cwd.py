from __future__ import annotations

import json
import os
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.projects import locate
from blueprint.runner import run, scoped
from blueprint.testing import run_cli

from blueprint import gate_test, node_test

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_TS = json.dumps({"name": "web", "scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "1", "typescript": "5"}})


def _two_projects(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", '[project]\nname = "a"\nversion = "0"\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("frontend/package.json", _TS)


def _rows(repo: Repo, where: Path) -> dict[str, str]:
    root, project = locate(where, repo.env)
    return {r.id: r.project for r in scoped(run(root, concern="stack", env=repo.env), project).rows}


def test_from_the_root_every_project_is_judged(repo: Repo) -> None:
    _two_projects(repo)
    assert {p for p in _rows(repo, repo.root).values() if p} == {"backend", "frontend"}


def test_from_a_project_folder_only_that_project_is_judged(repo: Repo) -> None:
    _two_projects(repo)
    rows = _rows(repo, repo.root / "frontend")
    assert rows
    assert set(rows.values()) == {"frontend"}


def test_locate_finds_the_repo_root_and_the_project_folder(repo: Repo) -> None:
    _two_projects(repo)
    assert locate(repo.root, repo.env) == (repo.root.resolve(), ".")
    assert locate(repo.root / "backend", repo.env) == (repo.root.resolve(), "backend")
    repo.write("backend/src/m.py", "x = 1\n")
    assert locate(repo.root / "backend" / "src", repo.env) == (repo.root.resolve(), "backend")


def test_a_single_project_repo_is_never_scoped(repo: Repo) -> None:
    repo.write("package.json", _TS)
    assert locate(repo.root, repo.env) == (repo.root.resolve(), ".")


@pytest.mark.parametrize(
    "command", ["node-test", "gate-test", "staged-guard", "committed-guard"], ids=lambda command: f"shelf-hc8i-{command}"
)
def test_hook_environment_keeps_project_commands_relative_to_the_linked_worktree(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], command: str
) -> None:
    for name in tuple(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    _two_projects(repo)
    repo.write("frontend/src/a.ts", "export const value = 1;\n")
    repo.write("frontend/src/a.test.ts", 'import {test} from "vitest"; test("value", () => {});\n')
    local = '[project]\nname = "a"\nversion = "0"\n[tool.uv.sources]\nany-llm = { path = "../shelf/packages/any-llm" }\n'
    if command == "committed-guard":
        repo.write("backend/pyproject.toml", local)
    repo.git("add", "-A")
    repo.git("commit", "-qm", "base")
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    linked = repo.root.parent / "linked"
    repo.git("worktree", "add", "--detach", str(linked))
    git_dir = (linked / ".git").read_text().strip().removeprefix("gitdir: ")
    monkeypatch.setenv("GIT_DIR", git_dir)
    monkeypatch.setenv("GIT_INDEX_FILE", f"{git_dir}/commit-index")
    repo.git("-C", str(linked), "read-tree", "HEAD")
    monkeypatch.chdir(linked / "backend")
    if command == "node-test":
        source = linked / "frontend/src/a.ts"
        source.write_text("export const value = 2;\n")
        repo.git("-C", str(linked), "add", "frontend/src/a.ts")
        tool = repo.write_executable("pnpm", '#!/bin/sh\npwd\nprintf "%s\\n" "$@"\n')
        monkeypatch.setenv("PATH", f"{tool.parent}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.chdir(linked / "frontend")
        assert node_test.main([]) == 0
        output = capfd.readouterr().out
        assert "related\n" in output
        assert str(source) in output
    elif command == "gate-test":

        def execute(cmd: list[str], *, cwd: Path, stdin: str | None, env: dict[str, str]) -> tuple[int, str]:
            listed = subprocess.run(
                ["git", "ls-files", "-z"], cwd=cwd, env=env, capture_output=True, text=True, check=True, timeout=60
            ).stdout.split("\0")
            assert "pyproject.toml" in listed
            assert "backend/pyproject.toml" not in listed
            return 0, ""

        assert gate_test.run(linked / "backend", env=dict(os.environ), receipts=None, lease_root=None, whole=True, execute=execute) == 0
    else:
        if command == "staged-guard":
            manifest = linked / "backend/pyproject.toml"
            pinned = manifest.read_text()
            manifest.write_text(local)
            repo.git("-C", str(linked), "add", "backend/pyproject.toml")
            manifest.write_text(pinned)
        flags = ["--committed"] if command == "committed-guard" else []
        result = run_cli(["gate", "guard", *flags])
        assert result.returncode == 1, result.stdout + result.stderr
        assert "any-llm" in result.stderr
