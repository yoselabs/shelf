"""Render, and judge the render, with the blueprint the repo pins, not the one that runs `apply` (shelf-nbmm.162, .164).

The gate's `repo:blueprint` step runs the repo's pinned `blueprint gate render --check`. `apply` renders with the engine in its own
process, which may be another build than the pin (a checkout ahead of the tag it names), so the two renders differ and the gate is red
the moment apply ends. A consumer must be reproducible from its pin: the last write of an apply is the pinned engine's own render,
and the plan that follows judges the render with that same engine (the engine that renders is the engine that judges), so an apply
leaves a plan with nothing to write.
"""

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
_TIMEOUT = 300
_SUMMARY = "render: "  # the pinned engine's `--check` heads its list "render: N difference(s) from what the blueprint renders:"


def command(repo: Path) -> tuple[str, ...] | None:
    """The command that runs the pinned blueprint's render, in the folder the gate runs it from; None when the repo pins none."""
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
    return ("uv", "run", *project, "--frozen", "blueprint", "gate", "render")


def run(repo: Path, env: Mapping[str, str]) -> tuple[str, ...] | None:
    """Render with the pinned engine; the command it ran, or None when the repo pins none. A failure raises (BlueprintError)."""
    argv = command(repo)
    if argv is not None:
        upgrade_steps.run_process(argv, cwd=repo, env=env)
    return argv


@dataclass(frozen=True)
class Checked:
    """What the pinned engine's `gate render --check` answered."""

    code: int
    stderr: str


def run_check(argv: tuple[str, ...], *, cwd: Path, env: Mapping[str, str]) -> Checked:
    done = subprocess.run(argv, cwd=cwd, env=dict(env), capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return Checked(done.returncode, done.stderr)


def _differences(stderr: str) -> list[str]:
    """The drift lines of a `--check` report: the indented lines under its heading, up to the blank line before its advice."""
    lines = stderr.splitlines()
    heads = [at for at, line in enumerate(lines) if line.startswith(_SUMMARY) and "difference(s)" in line]
    if not heads:
        return []
    rest = lines[heads[0] + 1 :]
    return rest[: rest.index("")] if "" in rest else rest


@dataclass(frozen=True)
class Judged:
    """What differs between the repo and its render, and why the pinned engine did not judge it ("" when it did or none is pinned)."""

    lines: list[str]
    fallback: str = ""


def judge(repo: Path, env: Mapping[str, str]) -> Judged:
    """What differs between the repo and its render, as the pinned engine judges it (the gate's own verdict); the running engine's
    when the repo pins no blueprint, or the pinned one cannot answer: then `fallback` says why, for the plan's State line, and stderr
    says it too (the verdict is then not the gate's)."""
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
    """The drift lines of `judge`."""
    return judge(repo, env).lines
