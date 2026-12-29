from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING, Final, Protocol

from git_porcelain.fake import FakeRemote, FakeRepo, FakeWorktree
from git_porcelain.fake_plumbing import FakePlumbing
from git_porcelain.hardening import appended_config

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from git_porcelain.history import Identity

__all__ = ["LEAKS", "QUIET", "FakePlumbing", "FakeRemote", "FakeRepo", "FakeWorktree", "apply_hermetic_env", "git", "hermetic_env"]

QUIET: Final[Mapping[str, str]] = {
    "maintenance.auto": "false",
    "gc.auto": "0",
    "core.hooksPath": "/dev/null",
    "commit.gpgSign": "false",
    "init.templateDir": "",
}

LEAKS: Final = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_CONFIG_PARAMETERS",
    "GIT_LFS_SKIP_SMUDGE",
)


class _Env(Protocol):
    def setenv(self, name: str, value: str, prepend: str | None = None) -> None: ...
    def delenv(self, name: str, raising: bool = ...) -> None: ...  # noqa: FBT001


def hermetic_env(*, identity: Identity | None = None, config: Mapping[str, str] = QUIET, home: Path | None = None) -> dict[str, str | None]:
    env: dict[str, str | None] = dict.fromkeys(LEAKS)
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = "/dev/null"
    pairs = list(config.items())
    if identity is not None:
        pairs += [("user.name", identity.name), ("user.email", identity.email)]
    env |= appended_config({}, pairs)
    if home is not None:
        env["HOME"] = str(home)
    return env


def apply_hermetic_env(
    monkeypatch: _Env,
    *,
    identity: Identity | None = None,
    config: Mapping[str, str] = QUIET,
    home: Path | None = None,
) -> None:
    for name, value in hermetic_env(identity=identity, config=config, home=home).items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        msg = f"git {' '.join(args)} failed ({done.returncode}) in {cwd}: {done.stderr.strip()}"
        raise AssertionError(msg)
    return done.stdout
