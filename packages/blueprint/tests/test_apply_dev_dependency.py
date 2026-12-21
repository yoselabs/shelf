"""`dev.session-declared` names a fix for the `any-dev` dependency: apply adds it from the shelf snapshot tag, `uv` writes the lock."""

from __future__ import annotations

import subprocess
import tomllib
from typing import TYPE_CHECKING

import pytest
from blueprint import apply, shelf_sources
from blueprint.model import Verdict
from blueprint.runner import run

from packages.blueprint.tests.test_dev_rows import _ANY_DEV, _SPEC, _python_and_vite

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ROW = "dev.session-declared"
_URL = "https://github.com/yoselabs/shelf"
_REFERENCE = f"any-dev @ git+{_URL}@blueprint-v9#subdirectory=packages/any-dev"
_ADD = ["uv", "add", "--directory", "backend", "--group", "dev", _REFERENCE]
_LOCK = ["uv", "lock", "--directory", "backend"]
_PINNED_UV = "0.13.0"  # a2kay's .config/mise.toml pin: the oldest uv the fix must serve (its `uv add` has no `--git`)


class _Runner:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], cwd: Path) -> int:
        self.calls.append(argv)
        return 0


@pytest.fixture(autouse=True)
def _tag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shelf_sources, "snapshot_tag", lambda: "blueprint-v9")


def test_the_fix_adds_any_dev_to_the_dev_group_from_the_snapshot_tag_in_the_python_folder(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write(".config/dev.toml", _SPEC)
    runner = _Runner()
    shown = apply.apply(repo.root, _ROW, yes=False, runner=runner, env=repo.env)
    assert f"run: {' '.join(_ADD)}" in shown.diff
    assert f"then run: {' '.join(_LOCK)}" in shown.diff
    assert runner.calls == []
    done = apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env)
    assert done.applied is True
    assert runner.calls == [_ADD, _LOCK]


def test_a_repo_that_holds_the_dependency_gets_no_fix_so_a_second_apply_writes_nothing(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write("backend/pyproject.toml", _ANY_DEV)
    repo.write(".config/dev.toml", _SPEC)
    runner = _Runner()
    assert next(r for r in run(repo.root, concern="dev", env=repo.env).rows if r.id == _ROW).verdict is Verdict.PASSING
    assert apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env).applied is False
    assert runner.calls == []


def test_a_missing_spec_alone_has_no_fix_when_the_dependency_is_there(repo: Repo) -> None:
    _python_and_vite(repo)
    repo.write("backend/pyproject.toml", _ANY_DEV)
    runner = _Runner()
    done = apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env)
    assert done.applied is False
    assert runner.calls == []


_TAG_SOURCE = '{ git = "https://github.com/yoselabs/shelf", subdirectory = "packages/%s", tag = "blueprint-v9" }'
_A2KAY_SPEC = _SPEC.replace('cwd = "ui"', 'cwd = "frontend"')


def _a2kay_shaped(repo: Repo, *, dev_group: str, extra_sources: str = "") -> None:
    """a2kay layout: declared `mcp`, python in `backend`, vite in `frontend`, shelf sources on one tag."""
    sources = "\n".join(f"{name} = {_TAG_SOURCE % name}" for name in ("blueprint", "any-lease"))
    repo.write(
        "backend/pyproject.toml",
        f'[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n\n[dependency-groups]\ndev = {dev_group}\n\n'
        f"[tool.uv.sources]\n{sources}\n{extra_sources}",
    )
    repo.write("frontend/package.json", '{"name":"ui","devDependencies":{"vite":"8"}}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/vite.config.ts", "export default {};\n")
    repo.write(".config/dev.toml", _A2KAY_SPEC)
    repo.write(".config/blueprint.toml", '[profile.frameworks]\nmcp = "backend"\n')


def test_a_declared_framework_does_not_hide_the_vite_module_so_the_missing_dependency_fails_and_is_fixed(repo: Repo) -> None:
    _a2kay_shaped(repo, dev_group='["pytest"]')
    row = next(r for r in run(repo.root, concern="dev", env=repo.env).rows if r.id == _ROW)
    assert row.verdict is Verdict.FAILING
    assert "any-dev" in row.evidence
    runner = _Runner()
    done = apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env)
    assert done.applied is True
    assert runner.calls == [_ADD, _LOCK]


def test_the_a2kay_shaped_repo_that_holds_the_dependency_passes_and_a_second_apply_writes_nothing(repo: Repo) -> None:
    _a2kay_shaped(repo, dev_group='["pytest", "any-dev"]', extra_sources=f"any-dev = {_TAG_SOURCE % 'any-dev'}\n")
    assert next(r for r in run(repo.root, concern="dev", env=repo.env).rows if r.id == _ROW).verdict is Verdict.PASSING
    runner = _Runner()
    assert apply.apply(repo.root, _ROW, yes=True, runner=runner, env=repo.env).applied is False
    assert runner.calls == []


def _git(where: Path, *argv: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *argv], cwd=where, check=True, capture_output=True)


def _pinned_uv(argv: list[str], cwd: Path) -> int:
    """Run the fix's `uv ...` command with the uv a2kay pins, not the one on this machine."""
    return subprocess.run(["uvx", f"uv@{_PINNED_UV}", *argv[1:]], cwd=cwd, check=False, capture_output=True).returncode


def test_the_fix_runs_on_the_uv_a2kay_pins_and_leaves_a_locked_shelf_spelled_source(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shelf = tmp_path / "shelf"
    (shelf / "packages/any-dev/src/any_dev").mkdir(parents=True)
    (shelf / "packages/any-dev/src/any_dev/__init__.py").write_text("")
    (shelf / "packages/any-dev/pyproject.toml").write_text(
        '[project]\nname = "any-dev"\nversion = "0.1.0"\n[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
        '[tool.hatch.build.targets.wheel]\npackages = ["src/any_dev"]\n'
    )
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=shelf, check=True)
    _git(shelf, "add", "-A")
    _git(shelf, "commit", "-qm", "any-dev")
    _git(shelf, "tag", "blueprint-v9")
    url = shelf.as_uri()
    monkeypatch.setattr(shelf_sources, "canonical_url", lambda: url)
    _python_and_vite(repo)
    repo.write(".config/dev.toml", _SPEC)
    done = apply.apply(repo.root, _ROW, yes=True, runner=_pinned_uv, env=repo.env)
    assert done.applied is True, done.message
    written = tomllib.loads((repo.root / "backend/pyproject.toml").read_text())
    assert written["tool"]["uv"]["sources"]["any-dev"] == {"git": url, "subdirectory": "packages/any-dev", "tag": "blueprint-v9"}
    assert shelf_sources.problems(written) == []
    assert _pinned_uv(["uv", "lock", "--locked", "--directory", "backend"], repo.root) == 0
