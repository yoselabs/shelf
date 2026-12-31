from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from child_env import NotFound, find
from gate_runner import machine_history
from gate_runner.git_env import without_git_location
from gate_runner.machine_load import QuietMachine
from gate_runner.plan import Resources, detect, pool_decision, serial_slot
from gate_runner.plan import limiter as pool_line
from gate_runner.plan import workers as plan_workers
from gate_runner.pool_claims import Pool, cpu_activity, reserve
from stream_proc import run as run_process

from gate_runner_python._toml import items, strs, table
from gate_runner_python.cli_budget import cpu_only, isolated_args, rerun_test, under_load
from gate_runner_python.forward import Forward
from gate_runner_python.suite_selection import discover_test_files, empty_suites, explicit_filter
from gate_runner_python.toolchain import argv

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Mapping, Sequence

__all__ = ["RELEASE_CAP", "STAGE_IDLE_S", "STAGE_STALL_S", "Outcome", "Stage", "failed_suites", "run_tests"]

STAGE_IDLE_S = 1200.0
RELEASE_CAP = 8
RELEASE_RAM_GB = 1.0
STAGE_STALL_S = 300.0

_NO_TESTS = 5
_INTERRUPTED = 2
_UNKNOWN_SIZE = 1200
_SERIAL_SIZE = 50
_CASES_PER_FUNCTION = 1.5
_SCENARIO_CASE = re.compile(rb"^[ \t]*(?:Scenario:|\|)", re.MULTILINE)
_TEST_FUNCTION = re.compile(rb"^[ \t]*(?:async[ \t]+)?def test_", re.MULTILINE)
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
    failed: tuple[str, ...] = ()
    untrusted: tuple[str, ...] = ()
    not_judged: tuple[str, ...] = ()
    unfinished: tuple[str, ...] = ()
    empty: tuple[str, ...] = ()
    recovered: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return (
            not self.empty
            and not self.untrusted
            and not self.unfinished
            and all(_ok(stage) for stage in self.stages if stage.name != "quarantine")
        )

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
    allowed = returncode in {0, 1, _NO_TESTS} or (returncode == _INTERRUPTED and found.get("maxfail") is True)
    if not found.get("clean") or not allowed or (returncode in {1, _INTERRUPTED} and not bad):
        return None
    return bad


def _untrusted(stage: Stage, outcomes: dict[str, object] | None) -> bool:
    if stage.stopped:
        return False
    if outcomes is None or _bad_files(outcomes, stage.returncode) is None or outcomes.get("closed") is not True:
        return True
    return stage.returncode in {0, _NO_TESTS} and outcomes.get("complete") is not True


def _passed(paths: Sequence[str], cwd: Path, bad: Sequence[Path]) -> tuple[str, ...]:
    suites = {path: (cwd / path).resolve() for path in paths}
    if any(not any(f.is_relative_to(s) or s.is_relative_to(f) for s in suites.values()) for f in bad):
        return ()
    return tuple(path for path, s in suites.items() if not any(f.is_relative_to(s) or s.is_relative_to(f) for f in bad))


def failed_suites(paths: Sequence[str], cwd: Path, nodeids: Sequence[str]) -> dict[str, list[str]]:
    suites: dict[str, list[str]] = {}
    for path in paths:
        suite = (cwd / path.split("::")[0]).resolve()
        ids = [nodeid for nodeid in nodeids if (cwd / nodeid.split("::")[0]).resolve().is_relative_to(suite)]
        if ids:
            suites[path] = ids
    return suites


def _size(paths: Sequence[str], cwd: Path) -> int:
    functions = scenarios = 0
    for path in paths:
        if "::" in path:
            functions += 1
            continue
        target = cwd / path
        files = [target] if target.is_file() else discover_test_files(target)
        functions += sum(len(_TEST_FUNCTION.findall(file.read_bytes())) for file in files)
        scenarios += sum(len(_SCENARIO_CASE.findall(file.read_bytes())) for file in sorted(target.rglob("*.feature")))
    return round(functions * _CASES_PER_FUNCTION) + scenarios or _UNKNOWN_SIZE


def _lanes(path: str) -> tuple[set[str], tuple[str, ...] | None]:
    found = _outcomes(path)
    if found is None or not isinstance(found.get("lanes"), list):
        return {name for name, alone in _STAGES if alone}, None
    return set(strs(found.get("lanes"))), strs(found.get("deferred")) if "deferred" in found else None


@contextmanager
def _sized_pool(
    count: int,
    limits: tuple[int | None, int | None],
    on_output: Callable[[str], None] | None,
    *,
    env: Mapping[str, str],
    activity: Callable[[Path], float] = cpu_activity,
) -> Generator[Pool]:
    workers, grow_to = limits
    if count <= _SERIAL_SIZE:
        _record_pool(
            env,
            {
                "workers": 1,
                "tests": count,
                "cores": None,
                "load": None,
                "fair_share": None,
                "source": None,
                "busy": None,
                "claimed": None,
                "starting": None,
                "limited_by": "small selection",
            },
        )
        yield Pool(1, Resources(1, 0), env)
        return

    def say(message: str) -> None:
        if on_output is None:
            _say(message)
        else:
            on_output(message + "\n")

    def bounds(resources: Resources) -> dict[str, int]:
        sizing = {} if workers is None else {"cap": workers, "per_worker_tests": 1}
        if grow_to is not None:
            free = plan_workers(count, resources, cap=grow_to, per_worker_tests=1, ram_per_worker_gb=RELEASE_RAM_GB) == grow_to
            sizing = {"cap": grow_to if free else min(workers or grow_to // 2, grow_to), "per_worker_tests": 1}
        return sizing

    def size(resources: Resources) -> int:
        return plan_workers(count, resources, **bounds(resources))

    with reserve(detect(), env, size, say, activity=activity) as pool:
        sizing = bounds(pool.resources)
        _record_pool(env, pool_decision(count, pool.resources, **sizing))
        say(pool_line(count, pool.resources, **sizing))
        yield pool


def _record_pool(env: Mapping[str, str], decision: Mapping[str, object]) -> None:
    if unwritten := machine_history.record_pool(env, decision):
        _say(f"could not record pool in {env.get('GATE_DETAIL_DIR')}: {unwritten.error}")


def _say(line: str) -> None:
    sys.stderr.write(f"gate-runner: {line}\n")
    sys.stderr.flush()


@dataclass
class _StageRecovery:
    command: list[str]
    cwd: Path
    env: Mapping[str, str]
    machine: QuietMachine
    execute: Callable[..., subprocess.CompletedProcess[str]]

    def recover(self, stage: Stage, folder: str) -> Stage:
        if _ok(stage):
            return stage
        checkpoint = _interrupted_checkpoint(stage, folder)
        if checkpoint is None or not self.machine.sample(_say):
            return stage
        start = self.machine.wait(_say)
        failures = {node: value for node, value in table(checkpoint.get("failed")).items() if isinstance(value, str)}
        pending: set[str] = set()
        unfinished: set[str] = set()
        for nodeid in strs(checkpoint.get("active")):
            found, deferred = self._judge(nodeid, start=start)
            failures.update(found)
            if deferred:
                pending.add(nodeid)
                if deferred == "unfinished":
                    unfinished.add(nodeid)
            start = self.machine.sample(_say)
        return self._record(stage, folder, checkpoint, (failures, pending, unfinished))

    def _record(
        self,
        stage: Stage,
        folder: str,
        checkpoint: dict[str, object],
        verdict: tuple[dict[str, str], set[str], set[str]],
    ) -> Stage:
        failures, pending, unfinished = verdict
        manifest = _outcomes(f"{folder}/{stage.name}.lanes.json") or {}
        selected = strs(manifest.get("selected"))
        ran = set(strs(checkpoint.get("finished"))) | set(strs(checkpoint.get("active")))
        located = all((self.cwd / node.split("::")[0]).resolve().is_file() for node in failures.keys() | pending)
        complete = "selected" in manifest and set(selected) <= ran and located
        Path(f"{folder}/{stage.name}.outcomes.json").write_text(
            json.dumps(
                {
                    "clean": complete,
                    "complete": complete,
                    "closed": complete,
                    "maxfail": False,
                    "selected": len(selected),
                    "selected_files": sorted({str((self.cwd / node.split("::")[0]).resolve()) for node in selected}),
                    "recovered": sorted(strs(checkpoint.get("active"))),
                    "failed": sorted(failures),
                    "bad": sorted({str(self.cwd / node.split("::")[0]) for node in failures.keys() | pending}),
                    "not_judged": sorted(pending),
                    "unfinished": sorted(unfinished),
                }
            ),
            encoding="utf-8",
        )
        return Stage(stage.name, int(bool(failures or unfinished or not complete)), stage.seconds, None)

    def _judge(self, nodeid: str, *, start: bool | None) -> tuple[dict[str, str], str]:
        command = isolated_args(self.command, [])
        if any(word.startswith(("-n", "--numprocesses")) for word in [*self.command, *self.env.get("PYTEST_ADDOPTS", "").split()]):
            command += ["-n", "0"]
        done, failures, budget = rerun_test(nodeid, command, cwd=self.cwd, execute=self.execute, env=self.env)
        end = self.machine.sample(_say)
        loaded = under_load(start=start, end=end)
        if loaded and "gate_unfinished" in budget:
            _say(f"{nodeid}: not judged, machine overloaded, run again")
            return {}, "unfinished"
        if loaded and cpu_only(done, failures, budget, nodeid):
            _say(f"{nodeid}: not judged: machine overloaded")
            return {}, "cpu"
        _say(done.stdout + done.stderr)
        if done.returncode:
            return failures or {nodeid: "isolated rerun failed"}, ""
        return {}, ""


def _interrupted_checkpoint(stage: Stage, folder: str) -> dict[str, object] | None:
    checkpoint = _outcomes(f"{folder}/{stage.name}.budget.json.active")
    outcomes = _outcomes(f"{folder}/{stage.name}.outcomes.json")
    if checkpoint is None or outcomes is not None:
        return None
    if stage.stopped in {"stopped", "rss"}:
        return None
    if stage.stopped is None and stage.returncode != 1 and (stage.returncode or 0) >= 0:
        return None
    return checkpoint if _recoverable(checkpoint) else None


def _recoverable(checkpoint: dict[str, object]) -> bool:
    active = set(strs(checkpoint.get("active")))
    return (
        bool(active)
        and not (active & table(checkpoint.get("failed")).keys())
        and not (set(strs(checkpoint.get("pending"))) - active)
        and not strs(checkpoint.get("collect_failed"))
    )


@dataclass
class _Results:
    seconds: dict[str, float] = field(default_factory=dict)
    bad: list[Path] = field(default_factory=list)
    failed: set[str] = field(default_factory=set)
    judged: bool = True
    tests: int = 0
    incomplete: set[str] = field(default_factory=set)
    untrusted: set[str] = field(default_factory=set)
    not_judged: set[str] = field(default_factory=set)
    unfinished: set[str] = field(default_factory=set)
    selected: set[str] = field(default_factory=set)
    recovered: set[str] = field(default_factory=set)

    def reporting(self, path: Path, paths: Sequence[str], cwd: Path) -> str:
        suites = {name: str((cwd / name).resolve()) for name in paths}
        return json.dumps(
            {"passed": str(path), "suites": suites, "blocked": list(map(str, self.bad)) if self.judged else list(suites.values())}
        )

    def _absorb(self, outcomes: dict[str, object] | None) -> None:
        found = outcomes or {}
        self.tests += _selected(outcomes)
        self.not_judged.update(strs(found.get("not_judged")))
        self.unfinished.update(strs(found.get("unfinished")))
        self.selected.update(strs(found.get("selected_files")))
        self.recovered.update(strs(found.get("recovered")))

    def record(self, stage: Stage, folder: str, output: Callable[[str], None] | None) -> tuple[set[str], bool]:
        self.seconds.update(_read(f"{folder}/{stage.name}.json"))
        seen, deferred = _lanes(f"{folder}/{stage.name}.lanes.json")
        outcomes = _outcomes(f"{folder}/{stage.name}.outcomes.json")
        self._absorb(outcomes)
        if _untrusted(stage, outcomes):
            self.untrusted.add(stage.name)
        if not (
            stage.stopped is None
            and stage.returncode in {0, 1, _NO_TESTS}
            and outcomes is not None
            and outcomes.get("clean") is True
            and outcomes.get("complete") is True
            and outcomes.get("closed") is True
            and outcomes.get("maxfail") is False
        ):
            manifest = _outcomes(f"{folder}/{stage.name}.lanes.json")
            remaining = strs(manifest.get("remaining")) if manifest is not None else ()
            self.incomplete.update(remaining or ("",))
        if stage.name == "quarantine":
            return seen, False
        self.failed.update(strs(outcomes.get("failed")) if outcomes is not None else ())
        found = None if stage.stopped else _bad_files(outcomes, stage.returncode)
        self.judged = self.judged and found is not None
        self.bad += found or []
        if outcomes is None or outcomes.get("maxfail") is not True:
            return seen, False
        pending = seen if stage.name == "parallel" else seen & {"quarantine"}
        self.judged = self.judged and (not pending or deferred is not None)
        self.bad.extend(Path(path).resolve() for path in deferred or ())
        if output is not None:
            output("gate-runner-python: stopped early after the first test failure (GATE_TEST_FAIL_FAST=0 runs to the end)\n")
        return seen, True

    def outcome(self, stages: list[Stage], paths: Sequence[str], cwd: Path, manual: Sequence[str]) -> Outcome:
        empty = empty_suites(paths, cwd, self.selected)
        rejected = empty if not self.incomplete and not self.untrusted and not explicit_filter(manual) else ()
        for path in rejected:
            _say(
                f"{path}: test files but selected zero tests across all lanes; "
                "check pytest addopts, PYTEST_ADDOPTS and collection hooks; no suite receipt recorded"
            )
        return Outcome(
            tuple(stages),
            self.tests,
            self.seconds,
            tuple(path for path in _passed(paths, cwd, self.bad) if path not in empty) if self.judged and not self.not_judged else (),
            tuple(sorted(self.failed)),
            tuple(sorted(self.untrusted)),
            not_judged=tuple(sorted(self.not_judged)),
            unfinished=tuple(sorted(self.unfinished)),
            empty=rejected,
            recovered=tuple(sorted(self.recovered)),
        )

    def save_retry(self, retry: Path, paths: Sequence[str], cwd: Path) -> None:
        retry.parent.mkdir(parents=True, exist_ok=True)
        blocked = failed_suites(paths, cwd, sorted(self.incomplete))
        failures = failed_suites(paths, cwd, sorted(self.failed))
        kept = {
            path: ids
            for path, ids in failures.items()
            if path not in blocked and "" not in self.incomplete and not self.untrusted and not self.not_judged and not self.unfinished
        }
        retry.write_text(json.dumps(kept), encoding="utf-8")


def _retry_paths(paths: Sequence[str], retry: Path | None) -> list[str]:
    prior = _outcomes(str(retry)) if retry is not None else None
    return [
        node
        for path in paths
        for node in (
            strs(prior.get(path))
            if prior is not None and strs(prior.get(path)) and all("::" in node for node in strs(prior.get(path)))
            else (path,)
        )
    ]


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
    progress: Path | None = None,
    grow_to: int | None = None,
    command: Sequence[str] | None = None,
    activity: Callable[[Path], float] = cpu_activity,
) -> Outcome:
    env = {k: v for k, v in without_git_location(env).items() if k != "PYTHONDONTWRITEBYTECODE"}
    retry_name = env.pop("BLUEPRINT_RELEASE_RETRY", None)
    retry = Path(retry_name) if retry_name else None
    selected = _retry_paths(paths, retry)
    if retry is not None:
        retry.unlink(missing_ok=True)
    lanes = {name for name, alone in _STAGES if alone}
    with (
        _sized_pool(_size(selected, cwd), (workers, grow_to), on_output, env=env, activity=activity) as pool,
        tempfile.TemporaryDirectory() as scratch,
    ):
        stages: list[Stage] = []
        results = _Results()
        env = {"PYTEST_DEBUG_TEMPROOT": scratch, **{k: v for k, v in pool.env.items() if k not in {"GATE_DETAIL_DIR", "GATE_STEP"}}}
        for name, alone in _STAGES:
            if name != "parallel" and name not in lanes:
                continue
            cmd = [
                *(argv("pytest", cwd) if command is None else command),
                "-p",
                "no:cacheprovider",
                "-q",
                "-p",
                "gate_runner_python.lanes_plugin",
                f"--gate-runner-lane={name}",
                f"--gate-runner-durations={scratch}/{name}.json",
                f"--gate-runner-outcomes={scratch}/{name}.outcomes.json",
                f"--gate-runner-lanes={scratch}/{name}.lanes.json",
                f"--gate-budget-results={scratch}/{name}.budget.json",
                *extra,
            ]
            if pool.workers > 1 and not alone and not any(word == "-n" or word.startswith(("-n", "--numprocesses")) for word in extra):
                cmd += ["-n", str(pool.workers)]
            if progress is not None:
                cmd.append(f"--gate-runner-progress={results.reporting(progress, paths, cwd)}")
            forward = None if on_output is None else Forward(on_output)
            slot = serial_slot(env=env, label=f"gate in {cwd}: {name}", say=_say) if alone else nullcontext(env)
            with slot as child:
                result = run_process(
                    _niced([*cmd, *selected], nice, child),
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
            stage = Stage(name, result.returncode, result.secs, result.timed_out)
            stage = _StageRecovery(cmd, cwd, env, QuietMachine(), subprocess.run).recover(stage, scratch)
            stages.append(stage)
            seen, early = results.record(stages[-1], scratch, on_output)
            if name == "parallel":
                lanes = seen
            if early or (stage.stopped and name == "parallel"):
                break
        if retry is not None:
            results.save_retry(retry, paths, cwd)
        return results.outcome(stages, paths, cwd, extra if progress is None and command is None else ())
