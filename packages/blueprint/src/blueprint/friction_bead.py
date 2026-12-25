from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.shelf_sources import blueprint_version

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    from blueprint.runner import Row, Run


def bead_text(repo: Path, run: Run, row_id: str, today: date) -> str | None:
    rows = [r for r in run.rows if r.id == row_id]
    if not rows:
        return None
    row = rows[0]
    return "\n".join(
        [
            f"title: blueprint friction: {row.id} ({repo.name})",
            f"search before filing: `bd search {row.id}`; a bead with this row id exists -> comment on it, do not file a second",
            "description:",
            f"  consumer: {repo.name}",
            f"  date: {today.isoformat()}",
            f"  blueprint: {blueprint_version()}, checkpoint set {run.set_hash}, row {row.key}",
            f"  verdict: {row.verdict.value}{_excused_by(row)}",
            f"  statement: {row.statement}",
            f"  evidence: {row.evidence or 'none'}",
            f"  remediation printed: {row.remediation or 'none'}",
            "  minimal reproduction: <fill in: the smallest repo shape that makes the row fail>",
            "  manual effort so far: <fill in: what the consumer did by hand>",
            "acceptance:",
            f"  a regression test reproduces the miss in blueprint's tests; after the release, `blueprint` on {repo.name} shows {row.id}",
            "  passing with no exception, or the exception naming this bead is removed",
        ]
    )


def _excused_by(row: Row) -> str:
    return f" (excused by {row.excused})" if row.excused else ""
