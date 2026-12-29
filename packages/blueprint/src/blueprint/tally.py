from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from blueprint.model import FixedBy, Verdict

if TYPE_CHECKING:
    from blueprint.model_types import Override, Profile
    from blueprint.waiver_deletion import Deletion


MACHINE_ROWS = frozenset(
    {"gate.clean-clone", "stack.tools-installed", "stack.python-installed", "stack.python-uv.uv-tool", "stack.pytest-temp-base"}
)


@dataclass(frozen=True)
class Row:
    id: str
    concern: str
    statement: str
    verdict: Verdict
    set_up: bool | None
    working: bool | None
    evidence: str
    remediation: str
    fixed_by: FixedBy
    blueprint_gap: bool = False
    layer: str = "generic"
    version: int = 1
    project: str = ""
    excused: str = ""
    judged: tuple[Verdict, str] | None = None

    @property
    def key(self) -> str:
        return f"{self.id}@{self.version}"


@dataclass(frozen=True)
class Run:
    profile: Profile
    set_hash: str
    rows: tuple[Row, ...]
    problems: tuple[str, ...]
    skipped_audit: int = 0
    overrides: tuple[Override, ...] = ()
    notices: tuple[str, ...] = ()
    waiver_deletions: tuple[Deletion, ...] = ()
    allow_deletions: tuple[Deletion, ...] = ()

    @property
    def exit_code(self) -> int:
        verdicts = {r.verdict for r in self.rows if not r.blueprint_gap}
        if any(fails_exit(r) for r in self.rows if not r.blueprint_gap) or self.problems:
            return 1
        return 2 if Verdict.NOT_CHECKED in verdicts else 0


def fails_exit(row: Row) -> bool:
    if not row.verdict.is_bad:
        return False
    if row.id == "stack.pytest-temp-base":
        return False
    return not (row.id == "gate.clean-clone" and row.fixed_by is FixedBy.OWNER)


def fails_unexcused(row: Row) -> bool:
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
    causes = _causes(run)
    repo_rows = [r for r in run.rows if r.id not in MACHINE_ROWS]
    passed = sum(r.verdict is Verdict.PASSING and not r.excused for r in repo_rows)
    failing = sum(r.verdict.is_bad for r in repo_rows)
    unrun = sum(count for count, _ in causes)
    split = ", ".join(f"{count} {name}" for count, name in causes if count)
    return f"{passed} pass, {failing} fail, {unrun} not run" + (f" ({split})" if split else "") + _machine_line(run)
