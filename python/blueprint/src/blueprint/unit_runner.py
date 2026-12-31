"""Run measured test units one at a time, caching each unit's coverage under its key.

The runner `blueprint gate test` hands gate-runner when a repo measures coverage.

    python -m blueprint.unit_runner --repo R --cache C --pytest-args "ARGS" PATH...

`PATH...` are the unit paths gate-runner left to run. Each unit runs once, with `COVERAGE_FILE` pointing into the cache, and its
data is kept
as `<unit>-<key>.cov` only when its tests passed without CLI pytest arguments. `combine` joins every unit's current key (run now or
earlier), so the floor covers the whole repo, including skipped units. Both `coverage run -m pytest` and pytest-cov are supported:
pytest-cov breaks some C
extensions' lazy import (duckdb), so a repo may need the first.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import shlex
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import stream_proc
from gate_runner.cli_state import receipts_for
from gate_runner.suite_results import not_judged, pytest_unfiltered
from gate_runner_python.stages import RELEASE_CAP, Outcome, run_tests

from blueprint import gate_observed, gate_units, observe_hook, toolchain
from blueprint.config import tool

KEY_LENGTH = 32
KEEP = 3
RUN_TIMEOUT = 4 * 3600.0
_TOOL_TIMEOUT = 600.0
Execute = Callable[..., Outcome]


def worktree_cache(shared: Path, repo: Path) -> Path:
    return shared / "".join(c if c.isalnum() else "_" for c in str(repo.resolve()))[-80:]


def data_file(cache: Path, unit: str, key: str) -> Path:
    return cache / f"{unit}-{key}.cov"


def cached(cache: Path, config: gate_units.Config, unit_keys: dict[str, str]) -> set[str]:
    return {
        f"{u.name}:{unit_keys[u.name]}"
        for u in config.units
        if not unit_keys[u.name].startswith(gate_units.UNCACHED) and data_file(cache, u.name, unit_keys[u.name]).is_file()
    }


def _command(repo: Path, mode: str, pytest_args: list[str], paths: tuple[str, ...]) -> list[str]:
    pytest_args = ["-p", "gate_runner_python.lanes_plugin", *pytest_args]
    if mode == "pytest-cov":
        return [
            *toolchain.for_stack("python").argv("pytest", repo),
            "--cov",
            "--cov-append",
            "--cov-fail-under=0",
            *pytest_args,
            *paths,
        ]
    return [
        *toolchain.for_stack("python").argv("coverage", repo),
        "run",
        "--parallel-mode",
        "-m",
        "pytest",
        *pytest_args,
        "-p",
        "gate_runner_python.cli_coverage",
        *paths,
    ]


def _combine_data(repo: Path, target: Path, files: list[Path]) -> bool:
    done = stream_proc.completed(
        [*toolchain.for_stack("python").argv("coverage", repo), "combine", "--keep", f"--data-file={target}", *map(str, files)],
        cwd=repo,
        check=False,
        timeout=_TOOL_TIMEOUT,
    )
    return done.returncode == 0


def _gather(repo: Path, target: Path) -> str | None:
    parts = sorted(p for p in target.parent.glob(f"{target.name}.*") if p.is_file())
    if target.is_file():
        parts.insert(0, target)
    if not parts:
        return "wrote no coverage data"
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        combined = Path(tmp) / "combined"
        if not _combine_data(repo, combined, parts):
            return "its parallel coverage data could not be combined"
        combined.replace(target)
    return None


def _prune(cache: Path, unit: str) -> None:
    files = sorted(cache.glob(f"{unit}-{'?' * KEY_LENGTH}.cov"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[KEEP:]:
        old.unlink(missing_ok=True)


def failure_limit(env: dict[str, str], *, whole: bool) -> str:
    disabled = env.get("GATE_TEST_FAIL_FAST", "1").lower() in {"0", "false", "no"}
    return "--maxfail=0" if whole or disabled else "--maxfail=1"


@dataclass
class _UnitReports:
    passed_path: str | None
    failed_path: str | None
    passed: list[str] = field(default_factory=list)
    failed: dict[str, list[str]] = field(default_factory=dict)

    def failures(self, paths: tuple[str, ...], nodeids: tuple[str, ...]) -> None:
        for path in paths:
            ids = [nodeid for nodeid in nodeids if gate_units.within(nodeid.partition("::")[0], path)]
            if ids:
                self.failed[path] = ids
        if self.failed_path:
            Path(self.failed_path).write_text(json.dumps(self.failed), encoding="utf-8")

    def completed(self, paths: tuple[str, ...], *, partial: bool) -> None:
        if not partial:
            self.passed.extend(paths)
            if self.passed_path:
                Path(self.passed_path).write_text("".join(f"{path}\n" for path in self.passed), encoding="utf-8")


@dataclass
class _Units:
    repo: Path
    cache: Path
    config: gate_units.Config
    pytest_args: list[str]
    whole: bool
    reports: _UnitReports
    execute: Execute
    statics: dict[str, str] = field(default_factory=dict)
    receipts: Path | None = None

    def _withheld(self, outcome: Outcome, unit: str, key: str, env: dict[str, str]) -> int | None:
        if outcome.not_judged:
            not_judged(env, "not judged: machine overloaded: " + ", ".join(outcome.not_judged))
        if outcome.not_judged or outcome.recovered:
            data_file(self.cache, unit, key).unlink(missing_ok=True)
        if outcome.recovered:
            sys.stderr.write(
                f"blueprint: unit {unit}: tests cut off by an overloaded machine were rerun alone, so its coverage is incomplete: "
                "run again\n"
            )
            return 1
        if not outcome.ok:
            return 1
        return None

    def run(self, unit: gate_units.Unit, todo: tuple[str, ...], key: str) -> int:
        settings = tool(self.repo)[0].test
        static = self.statics.get(unit.name, "")
        observing = bool(
            unit.observe
            and not self.whole
            and static
            and (key.startswith(gate_units.UNCACHED) or gate_observed.load(self.cache, unit.name, static) is not None)
        )
        before = _tree_state(self.repo) if observing else ""
        started = time.time()
        partial = not {posixpath.normpath(p) for p in unit.paths} <= {posixpath.normpath(p) for p in todo}
        with tempfile.TemporaryDirectory(dir=self.cache) as tmp:
            target = Path(tmp) / "data"
            env = {
                k: v
                for k, v in {**os.environ, **self.config.env, "COVERAGE_FILE": str(target), "COVERAGE_GATE_WORKERS": "1"}.items()
                if k not in {"GATE_RUNNER_PASSED", "GATE_RUNNER_FAILURES", "COVERAGE_PROCESS_CONFIG", "COVERAGE_PROCESS_START"}
            }
            seen = Path(tmp) / "observed"
            if observing:
                env = observe_hook.env_for(observe_hook.prepare(seen), env, (self.repo, self.repo.resolve()))
            options = [
                *(["-p", "randomly"] if self.whole and settings.randomize else []),
                *self.config.pytest_args,
                *self.pytest_args,
                failure_limit(env, whole=self.whole),
            ]
            outcome = self.execute(
                todo,
                cwd=self.repo,
                workers=settings.workers,
                env=env,
                wall=RUN_TIMEOUT,
                extra=options,
                command=_command(self.repo, self.config.coverage, [], ()),
                on_output=_show,
                grow_to=RELEASE_CAP if self.whole and settings.workers is None else None,
            )
            unfiltered = pytest_unfiltered(env)
            if unfiltered:
                self.reports.failures(todo, outcome.failed)
            if (code := self._withheld(outcome, unit.name, key, env)) is not None:
                return code
            if outcome.not_judged or not unfiltered:
                return 0
            filtered = any(arg not in {"--maxfail=0", "--maxfail=1"} for arg in self.pytest_args)
            if filtered:
                self.reports.completed(todo, partial=partial)
                return 0
            if partial:
                return 0
            if (problem := _gather(self.repo, target)) is not None:
                sys.stderr.write(
                    f"blueprint: unit {unit.name} passed but {problem} ({self.config.coverage}); is it installed and enabled?\n"
                )
                return 1
            if observing:
                key = self._observed_key(unit, static, seen / "observed.log", before, started) or key
            target.replace(data_file(self.cache, unit.name, key))
            self.reports.completed(todo, partial=False)
        _prune(self.cache, unit.name)
        return 0

    def _observed_key(self, unit: gate_units.Unit, static: str, log: Path, before: str, started: float) -> str | None:
        found = gate_observed.parse(log, self.repo, started)
        if isinstance(found, str):
            return self._unkeyed(unit, found)
        if _tree_state(self.repo) != before:
            return self._unkeyed(unit, "its tests changed files in the repository")
        gate_observed.save(self.cache, unit.name, static, found)
        key = gate_observed.digest(self.repo, static, found, {**os.environ, **self.config.env})
        ledger = receipts_for(str(self.receipts) if self.receipts else None, self.repo)
        if ledger is not None:
            for path in unit.paths:
                ledger.record(path, key)
        return key

    def _unkeyed(self, unit: gate_units.Unit, why: str) -> None:
        sys.stderr.write(f"blueprint: unit {unit.name} passed but is not keyed on its reads: {why}\n")


def _tree_state(repo: Path) -> str:
    done = stream_proc.completed_text(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=repo,
        check=False,
        timeout=_TOOL_TIMEOUT,
        capture_output=True,
    )
    return gate_observed.tree_state(done.stdout)


def _show(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def run_units(
    repo: Path,
    cache: Path,
    config: gate_units.Config,
    paths: list[str],
    pytest_args: list[str],
    *,
    whole: bool,
    unit_keys: dict[str, str] | None = None,
    execute: Execute = run_tests,
    statics: dict[str, str] | None = None,
    receipts: Path | None = None,
) -> int:
    cache.mkdir(parents=True, exist_ok=True)
    unit_keys = unit_keys if unit_keys is not None else gate_units.keys(repo, config)
    reports = _UnitReports(os.environ.get("GATE_RUNNER_PASSED"), os.environ.get("GATE_RUNNER_FAILURES"))
    runner = _Units(repo, cache, config, pytest_args, whole, reports, execute, statics or {}, receipts)
    code = 0
    for unit in config.units:
        declared = [posixpath.normpath(p) for p in unit.paths]
        todo = tuple(p for p in paths if any(gate_units.within(p, folder) for folder in declared))
        if not todo:
            continue
        if failed := runner.run(unit, todo, unit_keys[unit.name]):
            code = failed
            if failure_limit({**os.environ, **config.env}, whole=whole) == "--maxfail=1":
                sys.stderr.write("blueprint: stopped early after the first test failure (GATE_TEST_FAIL_FAST=0 runs to the end)\n")
                return code
    return code


def combine(repo: Path, cache: Path, config: gate_units.Config, unit_keys: dict[str, str] | None = None) -> int:
    unit_keys = unit_keys if unit_keys is not None else gate_units.keys(repo, config)
    files = []
    for unit in config.units:
        file = data_file(cache, unit.name, unit_keys[unit.name])
        if not file.is_file():
            sys.stderr.write(f"blueprint: no coverage data for unit {unit.name}: the floor cannot be judged\n")
            return 1
        files.append(file)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        readable: list[Path] = []
        for index, file in enumerate(files):
            validated = Path(tmp) / str(index)
            if not _combine_data(repo, validated, [file]):
                sys.stderr.write(f"blueprint: unreadable coverage data {file}: the floor cannot be judged\n")
                return 1
            readable.append(validated)
        combined = str(Path(tmp) / "combined")
        py = toolchain.for_stack("python").argv("coverage", repo)
        steps = [[*py, "combine", "--keep", f"--data-file={combined}", *map(str, readable)]]
        report = [*py, "report", f"--data-file={combined}"]
        if config.floor is not None:
            report.append(f"--fail-under={config.floor:g}")
        steps.append(report)
        for step in steps:
            if stream_proc.completed(step, cwd=repo, check=False, timeout=_TOOL_TIMEOUT).returncode != 0:
                return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blueprint.unit_runner", description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--pytest-args", default="")
    parser.add_argument("--keys", default="", help="the units' keys as JSON, computed by the caller (default: computed here)")
    parser.add_argument("--statics", default="", help="the units' keys before observed reads, as JSON")
    parser.add_argument("--receipts", type=Path, help="gate-runner's receipts file (default: the git directory's)")
    parser.add_argument("--whole", action="store_true", help="run every unit to completion: the release run")
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    config = gate_units.load(args.repo)
    if config is None:
        sys.stderr.write("blueprint: no [tool.blueprint.test.units] in pyproject.toml\n")
        return 2
    return run_units(
        args.repo,
        args.cache,
        config,
        args.paths,
        shlex.split(args.pytest_args),
        whole=args.whole,
        unit_keys=json.loads(args.keys) if args.keys else None,
        statics=json.loads(args.statics) if args.statics else None,
        receipts=args.receipts,
    )


if __name__ == "__main__":
    sys.exit(main())
