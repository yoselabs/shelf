from __future__ import annotations

import os
import subprocess
from typing import TYPE_CHECKING

import process_lock
import pytest

from any_slot import Config, Pool
from any_slot.fakes import Script

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from pathlib import Path


@pytest.fixture
def env(tmp_path: Path) -> Iterator[Mapping[str, str]]:
    home = tmp_path / "home"
    home.mkdir()
    before = process_lock.held()
    yield {"PATH": os.environ.get("PATH", ""), "HOME": str(home)}
    for path in process_lock.held() - before:
        process_lock.ProcessLock(path=path).release()


@pytest.fixture
def git(env: Mapping[str, str]) -> Callable[..., str]:
    identity = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"}

    def run(path: Path, *args: str) -> str:
        return subprocess.run(("git", *args), cwd=path, check=True, capture_output=True, text=True, env={**env, **identity}).stdout.rstrip()

    return run


@pytest.fixture
def repo(tmp_path: Path, git: Callable[..., str]) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    (path / "a.txt").write_text("one", encoding="utf-8")
    (path / "deps.txt").write_text("v1", encoding="utf-8")
    (path / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    git(path, "add", ".")
    git(path, "commit", "-qm", "first")
    return path


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def config() -> Config:
    return Config(min_free_gb=0.0)


@pytest.fixture
def make(repo: Path, env: Mapping[str, str], script: Script, config: Config) -> Callable[[Config | None], Pool]:
    def build(chosen: Config | None = None) -> Pool:
        return Pool(repo, script, env, chosen or config)

    return build


@pytest.fixture
def pool(make: Callable[[Config | None], Pool]) -> Pool:
    return make(None)
