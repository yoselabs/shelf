"""The runner `blueprint gate test` hands gate-runner when a repo measures coverage: one unit at a time, each unit's data cached
under its key.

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
import subprocess
import sys
import tempfile
from pathlib import Path

from blueprint import gate_units, toolchain

KEY_LENGTH = 32
KEEP = 3
RUN_TIMEOUT = 4 * 3600.0
_TOOL_TIMEOUT = 600.0
_NO_TESTS = 5


def worktree_cache(shared: Path, repo: Path) -> Path:
    return shared / "".join(c if c.isalnum() else "_" for c in str(repo.resolve()))[-80:]


def data_file(cache: Path, unit: str, key: str) -> Path:
    return cache / f"{unit}-{key}.cov"


def cached(cache: Path, config: gate_units.Config, unit_keys: dict[str, str]) -> set[str]:
    return {f"{u.name}:{unit_keys[u.name]}" for u in config.units if data_file(cache, u.name, unit_keys[u.name]).is_file()}


def _selection(config: gate_units.Config, *, marks: bool, only: str) -> list[str]:
    if only:
        return [*config.every_mark(), "-m", only]
    return config.arguments() if marks else config.every_mark()


def _command(repo: Path, mode: str, pytest_args: list[str], paths: tuple[str, ...]) -> list[str]:
    if "--gate-runner-skip-long" in pytest_args:
        pytest_args = ["-p", "gate_runner_python.lanes_plugin", *pytest_args]
    if mode == "pytest-cov":
        return [*toolchain.for_stack("python").argv("pytest", repo), "--cov", "--cov-fail-under=0", *pytest_args, *paths]
    return [*toolchain.for_stack("python").argv("coverage", repo), "run", "-m", "pytest", *pytest_args, *paths]


def _gather(repo: Path, target: Path) -> str | None:
    parts = sorted(p for p in target.parent.glob(f"{target.name}.*") if p.is_file())
    if parts:
        done = subprocess.run(
            [*toolchain.for_stack("python").argv("coverage", repo), "combine", f"--data-file={target}", *map(str, parts)],
            check=False,
            timeout=_TOOL_TIMEOUT,
        )
        if done.returncode != 0:
            return "its parallel coverage data could not be combined"
    return None if target.is_file() else "wrote no coverage data"


def _prune(cache: Path, unit: str) -> None:
    files = sorted(cache.glob(f"{unit}-{'?' * KEY_LENGTH}.cov"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[KEEP:]:
        old.unlink(missing_ok=True)


def run_units(
    repo: Path,
    cache: Path,
    config: gate_units.Config,
    paths: list[str],
    pytest_args: list[str],
    *,
    marks: bool,
    unit_keys: dict[str, str] | None = None,
    only: str = "",
) -> int:
    cache.mkdir(parents=True, exist_ok=True)
    unit_keys = unit_keys if unit_keys is not None else gate_units.keys(repo, config)
    os.environ.pop("GATE_RUNNER_PASSED", None)
    for unit in config.units:
        declared = [posixpath.normpath(p) for p in unit.paths]
        todo = tuple(p for p in paths if any(gate_units.within(p, folder) for folder in declared))
        if not todo:
            continue
        partial = not set(declared) <= {posixpath.normpath(p) for p in todo}
        unit_key = unit_keys[unit.name]
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            target = Path(tmp) / "data"
            env = {**os.environ, **config.env, "COVERAGE_FILE": str(target)}
            command = _command(repo, config.coverage, [*_selection(config, marks=marks, only=only), *pytest_args], todo)
            done = subprocess.run(command, cwd=repo, env=env, check=False, timeout=RUN_TIMEOUT)
            if only and done.returncode in (0, _NO_TESTS):
                continue
            if done.returncode != 0 and not (marks and done.returncode == _NO_TESTS):
                return done.returncode
            if any(arg != "--gate-runner-skip-long" for arg in pytest_args) or partial:
                continue
            if (problem := _gather(repo, target)) is not None:
                sys.stderr.write(f"blueprint: unit {unit.name} passed but {problem} ({config.coverage}); is it installed and enabled?\n")
                return 1
            target.replace(data_file(cache, unit.name, unit_key))
        _prune(cache, unit.name)
    return 0


def combine(repo: Path, cache: Path, config: gate_units.Config, unit_keys: dict[str, str] | None = None) -> int:
    unit_keys = unit_keys if unit_keys is not None else gate_units.keys(repo, config)
    files = []
    for unit in config.units:
        file = data_file(cache, unit.name, unit_keys[unit.name])
        if not file.is_file():
            sys.stderr.write(f"blueprint: no coverage data for unit {unit.name}: the floor cannot be judged\n")
            return 1
        files.append(str(file))
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        combined = str(Path(tmp) / "combined")
        py = toolchain.for_stack("python").argv("coverage", repo)
        steps = [[*py, "combine", "--keep", f"--data-file={combined}", *files]]
        report = [*py, "report", f"--data-file={combined}"]
        if config.floor is not None:
            report.append(f"--fail-under={config.floor:g}")
        steps.append(report)
        for step in steps:
            if subprocess.run(step, cwd=repo, check=False, timeout=_TOOL_TIMEOUT).returncode != 0:
                return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blueprint.unit_runner", description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--pytest-args", default="")
    parser.add_argument("--keys", default="", help="the units' keys as JSON, computed by the caller (default: computed here)")
    parser.add_argument("--only", default="", help="run just this mark expression (the slow pass); keeps no coverage data")
    parser.add_argument("--whole", action="store_true", help="run every mark: the release run")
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
        marks=not args.whole,
        unit_keys=json.loads(args.keys) if args.keys else None,
        only=args.only,
    )


if __name__ == "__main__":
    sys.exit(main())
