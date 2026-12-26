from __future__ import annotations

import json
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
from gate_runner_python.toolchain import argv

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = ["Outcome", "Stage", "run_tests"]

_NO_TESTS = 5
_STAGES: tuple[tuple[str, bool], ...] = (("parallel", False), ("serial", True), ("quarantine", True))


@dataclass(frozen=True)
class Stage:
    name: str
    returncode: int | None
    seconds: float
    stopped: Literal["wall", "idle", "stopped", "rss"] | None


@dataclass(frozen=True)
class Outcome:
    stages: tuple[Stage, ...]
    tests: int = 0
    durations: Mapping[str, float] = field(default_factory=dict)
    passed: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return all(_ok(stage) for stage in self.stages if stage.name != "quarantine")

    @property
    def quarantined_failed(self) -> bool:
        return any(not _ok(stage) for stage in self.stages if stage.name == "quarantine")


def _ok(stage: Stage) -> bool:
    return stage.stopped is None and stage.returncode in (0, _NO_TESTS)


def _niced(cmd: list[str], nice: int, env: Mapping[str, str]) -> list[str]:
    if not nice:
        return cmd
    try:
        found = find("nice", env)
    except NotFound:
        return cmd
    return [str(found.path), "-n", str(nice), *cmd]


def _read(path: str) -> dict[str, float]:
    try:
        return {str(k): float(v) for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items()}
    except FileNotFoundError:
        return {}


def _bad_files(path: str, returncode: int | None) -> list[Path] | None:
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    bad = [Path(name).resolve() for name in found["bad"]]
    if not found["clean"] or returncode not in {0, 1, _NO_TESTS} or (returncode == 1 and not bad):
        return None
    return bad


def _passed(paths: Sequence[str], cwd: Path, bad: Sequence[Path]) -> tuple[str, ...]:
    suites = {path: (cwd / path).resolve() for path in paths}
    if any(not any(f.is_relative_to(s) or s.is_relative_to(f) for s in suites.values()) for f in bad):
        return ()
    return tuple(path for path, s in suites.items() if not any(f.is_relative_to(s) or s.is_relative_to(f) for f in bad))


def _collect(paths: Sequence[str], *, cwd: Path, wall: float, idle: float, env: Mapping[str, str], nice: int = 0) -> tuple[int, set[str]]:
    heard: list[str] = []
    cmd = [
        *argv("pytest", cwd),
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
    wall: float = 3600.0,
    idle: float = 600.0,
    env: Mapping[str, str],
    on_output: Callable[[str], None] | None = None,
    extra: Sequence[str] = (),
    nice: int = 0,
) -> Outcome:
    env = {k: v for k, v in env.items() if k != "PYTHONDONTWRITEBYTECODE"}
    count, lanes = _collect(paths, cwd=cwd, wall=wall, idle=idle, env=env, nice=nice)
    if workers is None:
        resources = detect()
        pool = plan_workers(count, resources)
        if on_output is not None:
            on_output(pool_line(count, resources) + "\n")
    else:
        pool = workers
    stages: list[Stage] = []
    seconds: dict[str, float] = {}
    bad: list[Path] = []
    judged = count > 0
    scratch = tempfile.TemporaryDirectory()
    env = {"PYTEST_DEBUG_TEMPROOT": scratch.name, **env}
    for name, alone in _STAGES:
        if name != "parallel" and name not in lanes:
            continue
        cmd = [
            *argv("pytest", cwd),
            "-p",
            "no:cacheprovider",
            "-q",
            "-p",
            "gate_runner_python.lanes_plugin",
            f"--gate-runner-lane={name}",
            f"--gate-runner-durations={scratch.name}/{name}.json",
            f"--gate-runner-outcomes={scratch.name}/{name}.outcomes.json",
            *extra,
        ]
        if pool > 1 and not alone:
            cmd += ["-n", str(pool)]
        result = run_process(
            _niced([*cmd, *paths], nice, env), cwd=cwd, env=env, on_stdout=on_output, on_stderr=on_output, timeout=wall, idle=idle
        )
        stages.append(Stage(name, result.returncode, result.secs, result.timed_out))
        seconds.update(_read(f"{scratch.name}/{name}.json"))
        if name != "quarantine":
            found = None if result.timed_out else _bad_files(f"{scratch.name}/{name}.outcomes.json", result.returncode)
            judged = judged and found is not None
            bad += found or []
        if result.timed_out and name == "parallel":
            break
    scratch.cleanup()
    return Outcome(tuple(stages), count, seconds, _passed(paths, cwd, bad) if judged else ())
