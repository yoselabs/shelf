from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING, Protocol

import app_dirs
from child_env import NotFound, find
from stream_proc import run_inherited

from any_stt.errors import AnySpeechError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

APP = "any-stt"
FLUIDAUDIO_REPO = "https://github.com/FluidInference/FluidAudio"
FLUIDAUDIO_COMMIT = "0b1f46289fe27d95b5e66ad8be46e64f5ee02ae7"
BINARY = "fluidaudiocli"
COMMIT_SUFFIX = ".commit"
_STEP_TIMEOUT = 3600.0


class SetupError(AnySpeechError):
    pass


class StepRunner(Protocol):
    def __call__(self, args: Sequence[str | Path], *, cwd: Path | None = None) -> None: ...


def installed_binary(env: Mapping[str, str], home: Path) -> Path:
    return app_dirs.state_dir(APP, env=env, home=home) / "bin" / BINARY


def _run(args: Sequence[str | Path], *, cwd: Path | None = None) -> None:
    argv = [str(a) for a in args]
    exit_ = run_inherited(argv, cwd=cwd, timeout=_STEP_TIMEOUT)
    if exit_ != 0:
        raise subprocess.CalledProcessError(exit_, argv)


def install_fluidaudio(
    env: Mapping[str, str],
    home: Path,
    *,
    run: StepRunner = _run,
    work: Path | None = None,
) -> Path:
    try:
        swift, git = find("swift", env).path, find("git", env).path
    except NotFound as error:
        message = f"`{error.name}` was not found: install Xcode (or its command line tools) and run `any-stt setup fluidaudio` again"
        raise SetupError(message) from error
    checkout = work or app_dirs.cache_dir(APP, env=env, home=home) / "fluidaudio-src"
    try:
        if not (checkout / ".git").exists():
            run([git, "clone", FLUIDAUDIO_REPO, checkout])
        run([git, "fetch", "origin", FLUIDAUDIO_COMMIT], cwd=checkout)
        run([git, "checkout", "--detach", FLUIDAUDIO_COMMIT], cwd=checkout)
        run([swift, "build", "-c", "release", "--product", BINARY], cwd=checkout)
    except (subprocess.CalledProcessError, OSError) as error:
        message = f"building FluidAudio failed: {error}"
        raise SetupError(message) from error
    built = checkout / ".build" / "release" / BINARY
    target = installed_binary(env, home)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, target)
    target.with_name(BINARY + COMMIT_SUFFIX).write_text(FLUIDAUDIO_COMMIT, encoding="utf-8")
    return target
