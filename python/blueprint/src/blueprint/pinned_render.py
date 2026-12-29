from __future__ import annotations

import subprocess
import sys
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import render, shelf_sources, upgrade_steps
from blueprint.names import canonical_name
from blueprint.stack_manifests import python_stack_folder

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_PACKAGE = "blueprint"
_TIMEOUT = 3600
_SUMMARY = "render: "


def command(repo: Path, step: str = "render") -> tuple[str, ...] | None:
    folder = python_stack_folder(repo)
    manifest = repo / folder / "pyproject.toml"
    if not manifest.is_file():
        return None
    try:
        data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return None
    if not any(canonical_name(name) == _PACKAGE for name in shelf_sources.sources(data)):
        return None
    project = () if folder == "." else ("--project", folder)
    return ("uv", "run", *project, "--frozen", "blueprint", "gate", step)


def run(repo: Path, env: Mapping[str, str]) -> tuple[str, ...] | None:
    argv = command(repo)
    if argv is not None:
        upgrade_steps.run_process(argv, cwd=repo, env=env)
    return argv


@dataclass(frozen=True)
class Checked:
    code: int
    stderr: str


def run_check(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> Checked:
    done = subprocess.run(argv, cwd=cwd, env=dict(env), capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return Checked(done.returncode, done.stderr)


def _differences(stderr: str) -> list[str]:
    lines = stderr.splitlines()
    heads = [at for at, line in enumerate(lines) if line.startswith(_SUMMARY) and "difference(s)" in line]
    if not heads:
        return []
    rest = lines[heads[0] + 1 :]
    return rest[: rest.index("")] if "" in rest else rest


@dataclass(frozen=True)
class Judged:
    lines: list[str]
    fallback: str = ""


def judge(repo: Path, env: Mapping[str, str]) -> Judged:
    argv = command(repo)
    if argv is None:
        return Judged(render.drift(repo))
    try:
        done = run_check((*argv, "--check"), cwd=repo, env=upgrade_steps.process_environment(env))
    except (OSError, subprocess.TimeoutExpired) as error:
        return _fallback(repo, str(error), "")
    if done.code == 0:
        return Judged([])
    if found := _differences(done.stderr):
        return Judged(found)
    return _fallback(repo, f"exit {done.code}", done.stderr)


def _fallback(repo: Path, why: str, child_stderr: str = "") -> Judged:
    sys.stderr.write(f"blueprint: the pinned blueprint could not judge the render ({why}); judged with the running engine\n")
    if cause := child_stderr.strip():
        sys.stderr.write("blueprint: the pinned engine said:\n" + "".join(f"  {line}\n" for line in cause.splitlines()))
    return Judged(render.drift(repo), why)


def drift(repo: Path, env: Mapping[str, str]) -> list[str]:
    return judge(repo, env).lines
