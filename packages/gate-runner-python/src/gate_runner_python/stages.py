"""Run pytest in stages: the parallel tests, then the `serial` ones alone, then the `quarantine` ones that can never block.

Each stage is one pytest process run under a wall and an idle limit; a limit stops its whole process tree (stream-proc). A stage selects its
lane through `lanes_plugin`, not `-m`, so the repo's own `-m` default stays in force. pytest exits 5 when a lane selects nothing:
that is not a failure. A repo declares the `serial` and `quarantine` markers itself.
"""

from __future__ import annotations

import json
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from child_env import NotFound, find
from gate_runner.plan import detect
from gate_runner.plan import limiter as pool_line
from gate_runner.plan import workers as plan_workers
from stream_proc import run as run_process

from gate_runner_python.lanes_plugin import PREFIX

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = ["Outcome", "Stage", "run_tests"]

_NO_TESTS = 5
# lane, runs alone (no worker pool)
_STAGES: tuple[tuple[str, bool], ...] = (("parallel", False), ("serial", True), ("quarantine", True))


@dataclass(frozen=True)
class Stage:
    """One pytest process: its marker stage, exit code, wall seconds, and why we stopped it (`wall` or `idle`), if we did."""

    name: str
    returncode: int | None
    seconds: float
    stopped: Literal["wall", "idle", "stopped"] | None


@dataclass(frozen=True)
class Outcome:
    """How the stages went, and how many tests were selected. `ok` ignores the quarantine stage; `quarantined_failed` reports it."""

    stages: tuple[Stage, ...]
    tests: int = 0
    durations: Mapping[str, float] = field(default_factory=dict)  # test id -> seconds (setup + call + teardown), every stage

    @property
    def ok(self) -> bool:
        return all(_ok(stage) for stage in self.stages if stage.name != "quarantine")

    @property
    def quarantined_failed(self) -> bool:
        return any(not _ok(stage) for stage in self.stages if stage.name == "quarantine")


def _ok(stage: Stage) -> bool:
    return stage.stopped is None and stage.returncode in (0, _NO_TESTS)


def _niced(cmd: list[str], nice: int, env: Mapping[str, str]) -> list[str]:
    """`cmd` started `nice` steps nicer than the caller, so a gate yields the box to the owner's; unchanged for 0 or without `nice`."""
    if not nice:
        return cmd
    try:
        found = find("nice", env)
    except NotFound:
        return cmd
    return [str(found.path), "-n", str(nice), *cmd]


def _read(path: str) -> dict[str, float]:
    """The test seconds a stage wrote; none when it was stopped before it could."""
    try:
        return {str(k): float(v) for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items()}
    except FileNotFoundError:
        return {}


def _collect(
    paths: Sequence[str], *, cwd: Path, python: str, wall: float, idle: float, env: Mapping[str, str], nice: int = 0
) -> tuple[int, set[str]]:
    """The number of selected tests and the lanes some are marked for: one collection, so an empty lane costs no process."""
    heard: list[str] = []
    cmd = [
        python,
        "-m",
        "pytest",
        "--collect-only",
        "-q",
        "-p",
        "gate_runner_python.lanes_plugin",
        "--gate-runner-report",
        "-p",
        "no:cacheprovider",
        *paths,
    ]

    def hear(line: str) -> None:
        if line.startswith(PREFIX):
            heard.extend(line.removeprefix(PREFIX).split())

    run_process(_niced(cmd, nice, env), cwd=cwd, env=env, on_stdout=hear, timeout=wall, idle=idle)
    return (int(heard[0]), set(heard[1:])) if heard and heard[0].isdigit() else (0, set())


def run_tests(
    paths: Sequence[str],
    *,
    cwd: Path,
    workers: int | None = 1,
    python: str = sys.executable,
    wall: float = 3600.0,
    idle: float = 600.0,
    env: Mapping[str, str],
    on_output: Callable[[str], None] | None = None,
    extra: Sequence[str] = (),
    nice: int = 0,
) -> Outcome:
    """Run `paths` with pytest in stages; `workers` > 1 spreads the parallel stage over that many xdist workers.

    `workers=None` sizes the pool to the number of selected tests and this box (`plan.workers` and `plan.detect`).

    `nice` raises every pytest process's niceness by that much (0 leaves it). `extra` is passed to every stage's pytest.
    Output lines (newline kept) go to `on_output`.
    """
    env = {k: v for k, v in env.items() if k != "PYTHONDONTWRITEBYTECODE"}  # agent hosts set it; children then recompile every import
    count, lanes = _collect(paths, cwd=cwd, python=python, wall=wall, idle=idle, env=env, nice=nice)
    if workers is None:
        resources = detect()
        pool = plan_workers(count, resources)
        if on_output is not None:
            on_output(pool_line(count, resources) + "\n")
    else:
        pool = workers
    stages: list[Stage] = []
    seconds: dict[str, float] = {}
    scratch = tempfile.TemporaryDirectory()
    # Pytest prunes the shared `pytest-of-<user>` at session start and that is charged to a test's CPU budget: a root of the run's own
    # (unless the caller set one) leaves nothing stale to prune.
    env = {"PYTEST_DEBUG_TEMPROOT": scratch.name, **env}
    for name, alone in _STAGES:
        if name != "parallel" and name not in lanes:
            continue
        cmd = [
            python,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-q",
            "-p",
            "gate_runner_python.lanes_plugin",
            f"--gate-runner-lane={name}",
            f"--gate-runner-durations={scratch.name}/{name}.json",
            *extra,
        ]
        if pool > 1 and not alone:
            cmd += ["-n", str(pool)]
        result = run_process(
            _niced([*cmd, *paths], nice, env), cwd=cwd, env=env, on_stdout=on_output, on_stderr=on_output, timeout=wall, idle=idle
        )
        stages.append(Stage(name, result.returncode, result.secs, result.timed_out))
        seconds.update(_read(f"{scratch.name}/{name}.json"))
        if result.timed_out and name == "parallel":
            break  # a stopped run says nothing about the stages after it
    scratch.cleanup()
    return Outcome(tuple(stages), count, seconds)
