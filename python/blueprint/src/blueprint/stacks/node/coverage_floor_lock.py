from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING

from blueprint import approvals, exception_records, node_test, ratchet
from blueprint.record_history import History
from blueprint.stacks.node import coverage_floors
from blueprint.stacks.node.cli_vitest import spawn
from blueprint.stacks.node.part_scope import coverage_parts
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.vitest_scope import scoped_suite

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.engine.ownership import Part

_MAXIMUM = 100
_SCALE = 100


def _owed_coverage_parts(repo: Path) -> tuple[Part, ...]:
    overrides = exception_records.accepted_overrides(repo, approvals.local_today())
    return tuple(part for part in coverage_parts(repo) if (coverage_floors.ROW, part.folder) not in overrides)


def pending(repo: Path) -> bool:
    return not coverage_floors.adopted(repo) or inputs_changed(repo)


def inputs_changed(repo: Path) -> bool:
    return any(coverage_floors.inputs_changed(repo, part.folder) for part in _owed_coverage_parts(repo))


def _measure_coverage_debt(repo: Path, execute: node_test.Execute) -> tuple[dict[str, int], set[str], list[str]]:
    measured: dict[str, int] = {}
    judged: set[str] = set()
    failures: list[str] = []
    for part in _owed_coverage_parts(repo):
        if coverage_floors.workspace_run(repo, part.folder):
            continue
        try:
            result = _measure_part_coverage(repo, part, execute)
        except (ValueError, OSError, KeyError, TypeError) as error:
            result = str(error)
        if result is None:
            continue
        if isinstance(result, str):
            reason = result.removeprefix(f"{part.folder}: ")
            message = f"{part.folder}: {' '.join(reason.splitlines())}"
            coverage_floors.measurement_failed(repo, part.folder, message)
            failures.append(message)
        else:
            measured.update(result)
            judged.add(part.folder)
    return measured, judged, failures


def _measure_part_coverage(repo: Path, part: Part, execute: node_test.Execute) -> dict[str, int] | str | None:
    settings = resolve_settings(repo, part)
    if not settings.has_minimum:
        return f"{settings.coverage_evidence}; no floors written"
    with scoped_suite(repo, part.folder, "measure") as suite:
        if suite.problem:
            return suite.problem
        if not settings.thresholds:
            return None
        argv = ["pnpm", "exec", "vitest", "run", "--coverage", *suite.options, "--passWithNoTests=false"]
        if node_test.run_suite(argv, repo / part.folder, execute):
            return "full coverage run failed; no floors written"
    path = repo / ".cache/blueprint/vitest" / part.folder / "suite/coverage/coverage-summary.json"
    total = json.loads(path.read_text(encoding="utf-8"))["total"]
    measured: dict[str, int] = {}
    for metric, limit in settings.thresholds.items():
        figure = total[metric]["pct"]
        if not isinstance(figure, (float, int)) or isinstance(figure, bool) or not 0 <= figure <= _MAXIMUM:
            return f"invalid measured {metric}: {figure}"
        if figure < limit:
            measured[f"{part.folder}::{metric}"] = _MAXIMUM * _SCALE - round(figure * _SCALE)
    return measured


def _lock_measurable_parts(repo: Path, execute: node_test.Execute) -> tuple[int, list[str]]:
    if why := coverage_floors.problem(repo):
        sys.stderr.write(why + "\n")
        return 1, []
    try:
        measured, judged, failures = _measure_coverage_debt(repo, execute)
        sys.stderr.writelines(f"coverage: {message}\n" for message in failures)
        changes = _lock_coverage_record(repo, measured, judged)
        for folder in judged:
            coverage_floors.measurement_failed(repo, folder, "")
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.stderr.write(f"coverage: {error}\n")
        return 1, []
    sys.stdout.write("\n".join(changes) + "\n")
    return 0, failures


def lock(repo: Path, *, execute: node_test.Execute = spawn) -> int:
    code, failures = _lock_measurable_parts(repo, execute)
    return code or int(bool(failures))


def adopt(repo: Path, *, execute: node_test.Execute = spawn) -> int:
    code, _failures = _lock_measurable_parts(repo, execute)
    return code


def _lock_coverage_record(repo: Path, measured: dict[str, int], judged: set[str]) -> list[str]:
    loaded = ratchet.load(repo)
    if isinstance(loaded, ratchet.Unreadable):
        raise TypeError(loaded.why)
    if not measured and coverage_floors.ROW not in loaded:
        if judged:
            coverage_floors.receipt(repo)
        return []
    held = coverage_floors.recorded(repo)
    measured = {key: value for key, value in held.items() if key.rsplit("::", 1)[0] not in judged} | measured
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
    if judged:
        coverage_floors.receipt(repo, previous=frozenset(previous))
    return [f"{coverage_floors.ROW}: {json.dumps(held)} -> {json.dumps(measured)}"] if held != measured else []
