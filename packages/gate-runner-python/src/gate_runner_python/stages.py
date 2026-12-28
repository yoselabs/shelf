from __future__ import annotations

import json
import re
import sys
import tempfile
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from child_env import NotFound, find
from gate_runner.plan import detect, serial_slot
from gate_runner.plan import limiter as pool_line
from gate_runner.plan import workers as plan_workers
from stream_proc import run as run_process

from gate_runner_python._toml import items, strs, table
from gate_runner_python.forward import Forward
from gate_runner_python.lanes_plugin import LANES
from gate_runner_python.toolchain import argv

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = ["STAGE_IDLE_S", "STAGE_STALL_S", "Outcome", "Stage", "run_tests"]

STAGE_IDLE_S = 1200.0
STAGE_STALL_S = 300.0

_NO_TESTS = 5
_UNKNOWN_SIZE = 1200
_SERIAL_SIZE = 50
_CASES_PER_FUNCTION = 1.5
_SCENARIO_CASE = re.compile(rb"^[ \t]*(?:Scenario:|\|)", re.MULTILINE)
_TEST_FUNCTION = re.compile(rb"^[ \t]*(?:async[ \t]+)?def test_", re.MULTILINE)
_UNWALKED = frozenset({"node_modules", "__pycache__"})
_STAGES: tuple[tuple[str, bool], ...] = (("parallel", False), ("serial", True), ("quarantine", True))


@dataclass(frozen=True)
class Stage:
    name: str
    returncode: int | None
    seconds: float
    stopped: Literal["wall", "idle", "stall", "stopped", "rss"] | None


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


def _outcomes(path: str) -> dict[str, object] | None:
    try:
        return table(json.loads(Path(path).read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None


def _selected(found: Mapping[str, object] | None) -> int:
    count = found.get("selected") if found is not None else None
    return count if isinstance(count, int) else 0


def _bad_files(found: Mapping[str, object] | None, returncode: int | None) -> list[Path] | None:
    if found is None:
        return None
    bad = [Path(str(name)).resolve() for name in items(found.get("bad"))]
    if not found.get("clean") or returncode not in {0, 1, _NO_TESTS} or (returncode == 1 and not bad):
        return None
    return bad


def _passed(paths: Sequence[str], cwd: Path, bad: Sequence[Path]) -> tuple[str, ...]:
    suites = {path: (cwd / path).resolve() for path in paths}
    if any(not any(f.is_relative_to(s) or s.is_relative_to(f) for s in suites.values()) for f in bad):
        return ()
    return tuple(path for path, s in suites.items() if not any(f.is_relative_to(s) or s.is_relative_to(f) for f in bad))


def _test_files(folder: Path) -> list[Path]:
    return [
        file
        for file in sorted(folder.rglob("*.py"))
        if (file.name.startswith("test_") or file.name.endswith("_test.py"))
        and not any(part.startswith(".") or part in _UNWALKED for part in file.relative_to(folder).parts[:-1])
    ]


def _size(paths: Sequence[str], cwd: Path) -> int:
    functions = scenarios = 0
    for path in paths:
        if "::" in path:
            functions += 1
            continue
        target = cwd / path
        files = [target] if target.is_file() else _test_files(target)
        functions += sum(len(_TEST_FUNCTION.findall(file.read_bytes())) for file in files)
        scenarios += sum(len(_SCENARIO_CASE.findall(file.read_bytes())) for file in sorted(target.rglob("*.feature")))
    return round(functions * _CASES_PER_FUNCTION) + scenarios or _UNKNOWN_SIZE


def _lanes(path: str) -> set[str]:
    try:
        return set(strs(json.loads(Path(path).read_text(encoding="utf-8"))))
    except FileNotFoundError:
        return set(LANES)


def _sized_pool(paths: Sequence[str], cwd: Path, workers: int | None, on_output: Callable[[str], None] | None) -> int:
    count = _size(paths, cwd)
    if count <= _SERIAL_SIZE:
        return 1
    resources = detect()
    sizing = {} if workers is None else {"cap": workers, "per_worker_tests": 1}
    if on_output is not None:
        on_output(pool_line(count, resources, **sizing) + "\n")
    return plan_workers(count, resources, **sizing)


def _say(line: str) -> None:
    sys.stderr.write(f"gate-runner: {line}\n")
    sys.stderr.flush()


def run_tests(
    paths: Sequence[str],
    *,
    cwd: Path,
    workers: int | None = 1,
    wall: float = 3600.0,
    idle: float = STAGE_IDLE_S,
    stall: float = STAGE_STALL_S,
    env: Mapping[str, str],
    on_output: Callable[[str], None] | None = None,
    extra: Sequence[str] = (),
    nice: int = 0,
) -> Outcome:
    env = {k: v for k, v in env.items() if k != "PYTHONDONTWRITEBYTECODE"}
    lanes = set(LANES)
    pool = _sized_pool(paths, cwd, workers, on_output)
    stages: list[Stage] = []
    seconds: dict[str, float] = {}
    bad: list[Path] = []
    judged = True
    tests = 0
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
        if name == "parallel":
            cmd.append(f"--gate-runner-lanes={scratch.name}/lanes.json")
        if pool > 1 and not alone and not any(word == "-n" or word.startswith(("-n", "--numprocesses")) for word in extra):
            cmd += ["-n", str(pool)]
        forward = None if on_output is None else Forward(on_output)
        slot = serial_slot(env=env, label=f"gate in {cwd}: {name}", say=_say) if alone else nullcontext(env)
        with slot as child:
            result = run_process(
                _niced([*cmd, *paths], nice, child),
                cwd=cwd,
                env=child,
                on_stdout_chunk=None if forward is None else forward.feed,
                on_stderr=on_output,
                timeout=wall,
                idle=idle,
                stall=stall or None,
            )
        if forward is not None:
            forward.close()
        stages.append(Stage(name, result.returncode, result.secs, result.timed_out))
        seconds.update(_read(f"{scratch.name}/{name}.json"))
        if name == "parallel":
            lanes = _lanes(f"{scratch.name}/lanes.json")
        outcomes = _outcomes(f"{scratch.name}/{name}.outcomes.json")
        tests += _selected(outcomes)
        if name != "quarantine":
            found = None if result.timed_out else _bad_files(outcomes, result.returncode)
            judged = judged and found is not None
            bad += found or []
        if result.timed_out and name == "parallel":
            break
    scratch.cleanup()
    return Outcome(tuple(stages), tests, seconds, _passed(paths, cwd, bad) if judged else ())
