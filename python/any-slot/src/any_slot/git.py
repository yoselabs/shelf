from __future__ import annotations

from typing import TYPE_CHECKING

import git_porcelain
import stream_proc

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["Git"]

_IDENTITY = {
    "GIT_AUTHOR_NAME": "slot",
    "GIT_AUTHOR_EMAIL": "slot@localhost",
    "GIT_COMMITTER_NAME": "slot",
    "GIT_COMMITTER_EMAIL": "slot@localhost",
}
_TIMEOUT_S = 900.0


class Git:
    def __init__(self, ambient: Mapping[str, str], timeout_s: float = _TIMEOUT_S) -> None:
        kept = {key: value for key, value in ambient.items() if not key.startswith("GIT_")}
        self._env = {**kept, **_IDENTITY, **git_porcelain.hardened_env(kept)}
        self._timeout_s = timeout_s

    def run(self, cwd: Path, *args: str, index: str | None = None, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        return self._call(cwd, args, index, stdin, check=True)

    def attempt(self, cwd: Path, *args: str, index: str | None = None) -> subprocess.CompletedProcess[str]:
        return self._call(cwd, args, index, None, check=False)

    def out(self, cwd: Path, *args: str, index: str | None = None, stdin: str | None = None) -> str:
        return self.run(cwd, *args, index=index, stdin=stdin).stdout

    def ok(self, cwd: Path, *args: str) -> bool:
        return self.attempt(cwd, *args).returncode == 0

    def _call(
        self, cwd: Path, args: tuple[str, ...], index: str | None, stdin: str | None, *, check: bool
    ) -> subprocess.CompletedProcess[str]:
        env = {**self._env, "GIT_INDEX_FILE": index} if index else self._env
        return stream_proc.completed_text(
            ("git", *args), cwd=cwd, env=env, input=stdin, capture_output=True, check=check, timeout=self._timeout_s
        )
