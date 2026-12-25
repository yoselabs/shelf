from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import runner, tally
from blueprint.concerns.gate import gate_clone
from blueprint.model import REGISTRY, Verdict, without_git_location

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_SHOWN = 5
CLONE_ROW = "gate.clean-clone"


def once(repo: Path, env: Mapping[str, str]) -> runner.Run:
    return runner.run_audit(repo, env={**without_git_location(env), gate_clone.TREE_ENV: gate_clone.WORKING_TREE})


def skipped(_repo: Path, _env: Mapping[str, str]) -> None:
    return


def counts(found: runner.Run) -> dict[str, int]:
    tally: dict[str, int] = {}
    for row in found.rows:
        tally[row.verdict.value] = tally.get(row.verdict.value, 0) + 1
    return tally


def _audit_only() -> frozenset[str]:
    return frozenset(chk.id for chk in REGISTRY if chk.audit_only)


def failures(found: runner.Run) -> list[str]:
    named = [f"{row.id}: {row.evidence}" for row in found.rows if row.verdict.is_bad]
    return [*named, *found.problems]


def summary(found: runner.Run) -> str:
    only = _audit_only()
    bare = [row for row in found.rows if row.verdict.is_bad and row.id not in only]
    more = sum(row.verdict.is_bad and row.id in only for row in found.rows)
    shown = [f"{row.id}: {row.evidence}" for row in bare if row.id != CLONE_ROW] + list(found.problems)
    listed = len(bare) + len(found.problems)
    head = f"verification: {counts(found)}; {listed} failure(s) the bare plan lists, {more} more only the full audit judges"
    return "\n".join([head, *shown[:_SHOWN]])


def failing_rows(found: runner.Run) -> str:
    left_out = _audit_only()
    return ", ".join(row.id for row in found.rows if row.verdict.is_bad and row.id not in left_out) or "none"


def audit_only_failing_rows(found: runner.Run) -> str:
    only = _audit_only()
    return ", ".join(row.id for row in found.rows if row.verdict.is_bad and row.id in only) or "none"


def clone_line(found: runner.Run) -> str:
    row = next((r for r in found.rows if r.id == CLONE_ROW), None)
    return f"{CLONE_ROW}: {row.evidence}\n" if row is not None else ""


def red_gate(found: runner.Run) -> str:
    row = next((r for r in found.rows if r.id == CLONE_ROW), None)
    if row is None:
        return ""
    verdict, evidence = row.judged or (row.verdict, row.evidence)
    if verdict is not Verdict.FAILING or not tally.fails_unexcused(row):
        return ""
    return evidence.splitlines()[0]
