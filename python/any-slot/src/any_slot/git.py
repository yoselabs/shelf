from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import git_porcelain

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["Git"]

_IDENTITY = {
    "GIT_AUTHOR_NAME": "slot",
    "GIT_AUTHOR_EMAIL": "slot@localhost",
    "GIT_COMMITTER_NAME": "slot",
    "GIT_COMMITTER_EMAIL": "slot@localhost",
}


class Git:
    def __init__(self, ambient: Mapping[str, str]) -> None:
        kept = {key: value for key, value in ambient.items() if not key.startswith("GIT_")}
        self._env = {**kept, **_IDENTITY, **git_porcelain.hardened_env(kept)}

    def run(
        self, cwd: Path, *args: str, index: str | None = None, stdin: str | None = None, check: bool = True
    ) -> subprocess.CompletedProcess[str]:
        env = {**self._env, "GIT_INDEX_FILE": index} if index else self._env
        return subprocess.run(("git", *args), cwd=cwd, env=env, input=stdin, capture_output=True, text=True, check=check)

    def out(self, cwd: Path, *args: str, index: str | None = None, stdin: str | None = None) -> str:
        return self.run(cwd, *args, index=index, stdin=stdin).stdout

    def ok(self, cwd: Path, *args: str) -> bool:
        return self.run(cwd, *args, check=False).returncode == 0
