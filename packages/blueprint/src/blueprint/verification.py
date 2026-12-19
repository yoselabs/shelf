"""The one verification an apply ends with (shelf-nbmm.165): the whole audit, the audit-only checks included, run once on the
finished repo, and how its result is told.

An apply used to verify after the shelf pins moved and again, with its own clean-clone check, for every row fix: each judged a
half-written repo and each cost minutes. The writes stop first; this runs after the last of them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import runner
from blueprint.model import without_git_location

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_SHOWN = 5  # failures named in the summary


def once(repo: Path, env: Mapping[str, str]) -> runner.Run:
    """The full audit of `repo` as it is now; red findings stay report data."""
    return runner.run_audit(repo, env=without_git_location(env))


def skipped(_repo: Path, _env: Mapping[str, str]) -> None:
    """Verify nothing: the caller verifies once, after its last write."""
    return


def counts(found: runner.Run) -> dict[str, int]:
    """Rows per verdict."""
    tally: dict[str, int] = {}
    for row in found.rows:
        tally[row.verdict.value] = tally.get(row.verdict.value, 0) + 1
    return tally


def failures(found: runner.Run) -> list[str]:
    """Every failing row as `id: evidence`, then the run's own problems."""
    named = [f"{row.id}: {row.evidence}" for row in found.rows if row.verdict.is_bad]
    return [*named, *found.problems]


def summary(found: runner.Run) -> str:
    """The verdict counts, the failure count and the first failures."""
    named = failures(found)
    return "\n".join([f"verification: {counts(found)}; {len(named)} failure(s)", *named[:_SHOWN]])


def failing_rows(found: runner.Run) -> str:
    """Every failing row id, uncapped: the summary names the first few with their evidence, this names them all."""
    return ", ".join(row.id for row in found.rows if row.verdict.is_bad) or "none"
