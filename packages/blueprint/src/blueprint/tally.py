"""One line that says what a run judged and what it did not: a bare ratio hides rows that never ran."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from blueprint.model import FixedBy, Verdict

if TYPE_CHECKING:
    from blueprint.runner import Row, Run


# What depends on this machine, not the repo: a row of these (tools installed, the temp dir, the clean-clone gate's wall time under this
# box's load) varies with the box it runs on, so its verdict is reported apart and never counted in the repo's totals (shelf-nbmm.71).
MACHINE_ROWS = frozenset(
    {"gate.clean-clone", "stack.tools-installed", "stack.python-installed", "stack.python-uv.uv-tool", "stack.pytest-temp-base"}
)


def fails_exit(row: Row) -> bool:
    """Whether a red row fails the exit code. A machine row does only when a repo change or `blueprint apply` can fix it: a fresh clone
    that fails the gate, a missing tool. Over budget (owner's call), the temp dir's size and the like are a notice: the exit code must
    mean the same on a quiet box and a loaded one (shelf-nbmm.71, D15)."""
    if not row.verdict.is_bad:
        return False
    if row.id == "stack.pytest-temp-base":
        return False
    return not (row.id == "gate.clean-clone" and row.fixed_by is FixedBy.OWNER)


def fails_unexcused(row: Row) -> bool:
    """`fails_exit` for what the check found, ignoring any override or waiver on the row (apply's own verification, D18)."""
    return fails_exit(replace(row, verdict=row.judged[0])) if row.judged else fails_exit(row)


def _machine_line(run: Run) -> str:
    seen = [r for r in run.rows if r.id in MACHINE_ROWS and r.verdict is not Verdict.NOT_APPLICABLE]
    parts = [
        f"{count} {name}"
        for count, name in (
            (sum(r.verdict is Verdict.PASSING for r in seen), "pass"),
            (sum(r.verdict.is_bad for r in seen), "fail"),
            (sum(r.verdict is Verdict.NOT_CHECKED for r in seen), "not run"),
        )
        if count
    ]
    return f"; this machine, not counted above: {', '.join(parts)}" if parts else ""


def _causes(run: Run) -> list[tuple[int, str]]:
    rows = [r for r in run.rows if r.id not in MACHINE_ROWS]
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
    repo_rows = [r for r in run.rows if r.id not in MACHINE_ROWS]
    passed = sum(r.verdict is Verdict.PASSING and not r.excused for r in repo_rows)
    failing = sum(r.verdict.is_bad for r in repo_rows)
    unrun = sum(count for count, _ in causes)
    split = ", ".join(f"{count} {name}" for count, name in causes if count)
    return f"{passed} pass, {failing} fail, {unrun} not run" + (f" ({split})" if split else "") + _machine_line(run)
