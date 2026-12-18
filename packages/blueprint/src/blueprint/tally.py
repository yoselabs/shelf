"""One line that says what a run judged and what it did not: a bare ratio hides rows that never ran."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict

if TYPE_CHECKING:
    from blueprint.runner import Run


def _causes(run: Run) -> list[tuple[int, str]]:
    rows = run.rows
    unjudged = [r for r in rows if r.verdict is Verdict.NOT_CHECKED]
    return [
        (run.skipped_audit, "audit-only"),
        (sum(r.blueprint_gap for r in unjudged), "no standard"),
        (sum(not r.blueprint_gap for r in unjudged), "could not check"),
        (sum(r.excused == "override" for r in rows), "override"),
        (sum(r.excused == "waiver" for r in rows), "waiver"),
    ]


def line(run: Run) -> str:
    """`98 pass, 0 fail, 24 not run (17 audit-only, 6 no standard, 1 override)`; the cause list names only causes that occurred."""
    causes = _causes(run)
    passed = sum(r.verdict is Verdict.PASSING and not r.excused for r in run.rows)
    failing = sum(r.verdict.is_bad for r in run.rows)
    unrun = sum(count for count, _ in causes)
    split = ", ".join(f"{count} {name}" for count, name in causes if count)
    return f"{passed} pass, {failing} fail, {unrun} not run" + (f" ({split})" if split else "")
