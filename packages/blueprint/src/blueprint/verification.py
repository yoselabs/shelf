"""The one verification an apply ends with (shelf-nbmm.165): the whole audit, the audit-only checks included, run once on the
finished repo, and how its result is told.

An apply used to verify after the shelf pins moved and again, with its own clean-clone check, for every row fix: each judged a
half-written repo and each cost minutes. The writes stop first; this runs after the last of them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import runner, tally
from blueprint.concerns.gate import gate_clone
from blueprint.model import REGISTRY, Verdict, without_git_location

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_SHOWN = 5  # failures named in the summary
CLONE_ROW = "gate.clean-clone"  # the verification's slow part: its evidence names the passes, their trees, why and their seconds


def once(repo: Path, env: Mapping[str, str]) -> runner.Run:
    """The full audit of `repo` as it is now, its fresh-clone gate run once, on the working tree (D17); red findings stay report data."""
    return runner.run_audit(repo, env={**without_git_location(env), gate_clone.TREE_ENV: gate_clone.WORKING_TREE})


def skipped(_repo: Path, _env: Mapping[str, str]) -> None:
    """Verify nothing: the caller verifies once, after its last write."""
    return


def counts(found: runner.Run) -> dict[str, int]:
    """Rows per verdict."""
    tally: dict[str, int] = {}
    for row in found.rows:
        tally[row.verdict.value] = tally.get(row.verdict.value, 0) + 1
    return tally


def _audit_only() -> frozenset[str]:
    return frozenset(chk.id for chk in REGISTRY if chk.audit_only)


def failures(found: runner.Run) -> list[str]:
    """Every failing row as `id: evidence`, then the run's own problems."""
    named = [f"{row.id}: {row.evidence}" for row in found.rows if row.verdict.is_bad]
    return [*named, *found.problems]


def summary(found: runner.Run) -> str:
    """The verdict counts, the failure count and the first failures (the clean-clone row apart: `clone_line` tells it whole)."""
    only = _audit_only()
    bare = [row for row in found.rows if row.verdict.is_bad and row.id not in only]
    more = sum(row.verdict.is_bad and row.id in only for row in found.rows)
    shown = [f"{row.id}: {row.evidence}" for row in bare if row.id != CLONE_ROW] + list(found.problems)
    listed = len(bare) + len(found.problems)
    head = f"verification: {counts(found)}; {listed} failure(s) the bare plan lists, {more} more only the full audit judges"
    return "\n".join([head, *shown[:_SHOWN]])


def failing_rows(found: runner.Run) -> str:
    """The failing rows the bare plan lists too: the rows of the per-commit run, uncapped (the summary names only the first few)."""
    left_out = _audit_only()
    return ", ".join(row.id for row in found.rows if row.verdict.is_bad and row.id not in left_out) or "none"


def audit_only_failing_rows(found: runner.Run) -> str:
    """The failing rows only the full audit judges: the bare plan skips them (`blueprint --audit` lists them)."""
    only = _audit_only()
    return ", ".join(row.id for row in found.rows if row.verdict.is_bad and row.id in only) or "none"


def clone_line(found: runner.Run) -> str:
    """What the clean-clone row said, whole: each pass with its tree, why a second ran, the seconds. Empty when it did not run."""
    row = next((r for r in found.rows if r.id == CLONE_ROW), None)
    return f"{CLONE_ROW}: {row.evidence}\n" if row is not None else ""


def red_gate(found: runner.Run) -> str:
    """Why the fresh clone's `just check` is red, first line; empty when it passed, was not run, or only ran over budget (D15, D18).

    Judges what the check found, not the row: an override or waiver on `gate.clean-clone` excuses the plan's row, never this result."""
    row = next((r for r in found.rows if r.id == CLONE_ROW), None)
    if row is None:
        return ""
    verdict, evidence = row.judged or (row.verdict, row.evidence)
    if verdict is not Verdict.FAILING or not tally.fails_unexcused(row):
        return ""
    return evidence.splitlines()[0]
