from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

from blueprint import node_test, ratchet
from blueprint.record_history import History
from blueprint.stacks.node import coverage_floors
from blueprint.stacks.node.cli_vitest import spawn
from blueprint.stacks.node.part_scope import coverage_parts
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.vitest_scope import scoped_suite

if TYPE_CHECKING:
    from pathlib import Path

_MAXIMUM = 100
_SCALE = 100


def _measure_coverage_debt(repo: Path, execute: node_test.Execute) -> tuple[dict[str, int], list[str]]:
    measured: dict[str, int] = {}
    failures: list[str] = []
    for part in coverage_parts(repo):
        settings = resolve_settings(repo, part)
        minimum = settings.thresholds
        if not settings.has_minimum:
            message = f"{part.folder}: {settings.coverage_evidence}; no floors written"
            coverage_floors.measurement_failed(repo, part.folder, message)
            failures.append(message)
            continue
        if coverage_floors.workspace_run(repo, part.folder):
            continue
        with scoped_suite(repo, part.folder, "measure") as suite:
            if suite.problem:
                coverage_floors.measurement_failed(repo, part.folder, suite.problem)
                failures.append(suite.problem)
                continue
            if not minimum:
                continue
            argv = ["pnpm", "exec", "vitest", "run", "--coverage", *suite.options, "--passWithNoTests=false"]
            if node_test.run_suite(argv, repo / part.folder, execute):
                message = f"{part.folder}: full coverage run failed; no floors written"
                coverage_floors.measurement_failed(repo, part.folder, message)
                failures.append(message)
                continue
        coverage_floors.measurement_failed(repo, part.folder, "")
        path = repo / ".cache/blueprint/vitest" / part.folder / "suite/coverage/coverage-summary.json"
        total = json.loads(path.read_text(encoding="utf-8"))["total"]
        for metric, limit in minimum.items():
            figure = total[metric]["pct"]
            if not isinstance(figure, (float, int)) or isinstance(figure, bool) or not 0 <= figure <= _MAXIMUM:
                message = f"{part.folder}: invalid measured {metric}: {figure}"
                raise ValueError(message)
            if figure < limit:
                measured[f"{part.folder}::{metric}"] = _MAXIMUM * _SCALE - round(figure * _SCALE)
    return measured, failures


def lock(repo: Path, *, execute: node_test.Execute = spawn) -> int:
    if why := coverage_floors.problem(repo):
        sys.stderr.write(why + "\n")
        return 1
    try:
        measured, failures = _measure_coverage_debt(repo, execute)
        if failures:
            sys.stderr.writelines(f"coverage: {message}\n" for message in failures)
            return 1
        changes = _lock_coverage_record(repo, measured)
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.stderr.write(f"coverage: {error}\n")
        return 1
    sys.stdout.write("\n".join(changes) + "\n")
    return 0


def adopt(repo: Path, *, execute: node_test.Execute = spawn) -> int:
    if why := coverage_floors.problem(repo):
        sys.stderr.write(why + "\n")
        return 1
    try:
        measured, failures = _measure_coverage_debt(repo, execute)
        for message in failures:
            sys.stderr.write(f"coverage: {message}\n")
        _lock_coverage_record(repo, measured)
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.stderr.write(f"coverage: {error}\n")
        return 1
    return 0


def _lock_coverage_record(repo: Path, measured: dict[str, int]) -> list[str]:
    loaded = ratchet.load(repo)
    if isinstance(loaded, ratchet.Unreadable):
        raise TypeError(loaded.why)
    if not measured and coverage_floors.ROW not in loaded:
        return []
    held = coverage_floors.recorded(repo)
    baseline = ratchet.read_record(History(repo).read(ratchet.RECORD))
    if isinstance(baseline, ratchet.Unreadable):
        raise TypeError(baseline.why)
    base = baseline.get(coverage_floors.ROW, {})
    if not isinstance(base, dict):
        message = "invalid base coverage floor"
        raise TypeError(message)
    if any(value > base[key] for key, value in measured.items() if key in base):
        message = "refused, coverage floors only rise; measured coverage fell below its floor"
        raise ValueError(message)
    updated = dict(loaded)
    if measured:
        updated[coverage_floors.ROW] = measured
    else:
        updated.pop(coverage_floors.ROW, None)
    previous = coverage_floors.known(repo)
    (repo / ratchet.RECORD).parent.mkdir(parents=True, exist_ok=True)
    (repo / ratchet.RECORD).write_text(json.dumps(updated, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    coverage_floors.receipt(repo, previous=frozenset(previous))
    return [f"{coverage_floors.ROW}: {json.dumps(held)} -> {json.dumps(measured)}"] if held != measured else []
