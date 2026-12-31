from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner_python._toml import items, strs, table

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

_RERUN_TIMEOUT_S = 900
_TESTS_FAILED = 1
_COST_FIELDS = 2


def isolated_args(words: tuple[str, ...] | list[str], paths: list[str]) -> list[str]:
    args: list[str] = []
    pending = iter(words)
    paired = {
        "-n",
        "--numprocesses",
        "--dist",
        "--basetemp",
        "--gate-runner-progress",
        "--gate-runner-durations",
        "--gate-runner-outcomes",
        "--gate-runner-lanes",
        "--gate-budget-results",
    }
    for word in pending:
        if word in paired:
            next(pending, None)
        elif word in paths or word.startswith(
            (
                "--numprocesses=",
                "--dist=",
                "--basetemp=",
                "--gate-runner-progress=",
                "--gate-runner-durations=",
                "--gate-runner-outcomes=",
                "--gate-runner-lanes=",
                "--gate-budget-results=",
                "-n",
            )
        ):
            continue
        else:
            args.append(word)
    return args


def rerun_test(
    nodeid: str,
    command: list[str],
    *,
    cwd: Path,
    execute: Callable[..., subprocess.CompletedProcess[str]],
    env: Mapping[str, str],
) -> tuple[subprocess.CompletedProcess[str], dict[str, str], set[str], tuple[float, float] | None]:
    with tempfile.TemporaryDirectory(prefix="gate-budget-") as scratch:
        results = Path(scratch) / "results.json"
        try:
            done = execute(
                [
                    *command,
                    "-o",
                    "tmp_path_retention_policy=failed",
                    "--maxfail=0",
                    "--tb=long",
                    f"--basetemp={scratch}/pytest",
                    "--gate-budget-rerun",
                    f"--gate-budget-results={results}",
                    nodeid,
                ],
                env={k: v for k, v in env.items() if not k.startswith(("COVERAGE_", "COV_CORE_"))},
                cwd=cwd,
                capture_output=True,
                text=True,
                check=False,
                timeout=_RERUN_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            done = subprocess.CompletedProcess(command, _TESTS_FAILED, "", "")
            failures = {
                node: value for node, value in table(_json(Path(str(results) + ".active")).get("failed")).items() if isinstance(value, str)
            }
            if failures:
                return done, failures, set(), None
            return done, {nodeid: "isolated CPU rerun timed out"}, {"gate_unfinished"}, None
        return _rerun_result(nodeid, done, results)


def _json(path: Path) -> dict[str, object]:
    return table(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else {}


def cpu_note(cost: tuple[float, float]) -> str:
    seconds, limit = cost
    return f"{seconds:.1f}s of CPU against {limit:g}s"


def over_ceiling(cost: tuple[float, float] | None) -> bool:
    return cost is not None and cost[0] > 2 * cost[1]


def cpu_cost(recorded: object) -> tuple[float, float] | None:
    value = items(recorded)
    if len(value) == _COST_FIELDS:
        seconds, limit = value
        if (
            isinstance(seconds, (float, int))
            and isinstance(limit, (float, int))
            and all(math.isfinite(n) and n >= 0 for n in (seconds, limit))
        ):
            return float(seconds), float(limit)
    return None


def cpu_only(done: subprocess.CompletedProcess[str], failures: dict[str, str], budget: set[str], nodeid: str) -> bool:
    return done.returncode == _TESTS_FAILED and set(failures) == {nodeid} and nodeid in budget


def _rerun_result(
    nodeid: str,
    done: subprocess.CompletedProcess[str],
    results: Path,
) -> tuple[subprocess.CompletedProcess[str], dict[str, str], set[str], tuple[float, float] | None]:
    recorded = _json(results)
    active = _json(Path(str(results) + ".active"))
    failures = {name: value for name, value in table(recorded.get("failures")).items() if isinstance(value, str)}
    failures.update({name: value for name, value in table(active.get("failed")).items() if isinstance(value, str)})
    if done.returncode == 0 and (not recorded or strs(active.get("active")) or nodeid not in strs(recorded.get("ran"))):
        done = subprocess.CompletedProcess(done.args, _TESTS_FAILED, done.stdout, done.stderr)
    interrupted = nodeid in strs(active.get("active")) or done.returncode < 0
    if nodeid in strs(recorded.get("unfinished")) and nodeid not in strs(recorded.get("other")):
        return done, failures, {"gate_unfinished"}, None
    if nodeid not in failures and interrupted:
        return done, {nodeid: "isolated rerun did not finish"}, {"gate_unfinished"}, None
    return done, failures, set(strs(recorded.get("budget"))), cpu_cost(table(recorded.get("cpu")).get(nodeid))
