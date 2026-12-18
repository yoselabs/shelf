"""`blueprint relay`: the block that ends a run, which the owner pastes into a shelf session (SKILL.md used to hold the template).

Friction is classed, so the shelf does not blame blueprint for what is not its own: an engine defect, a template or CLI ergonomics
problem, the harness, or an agent's mistake (consumer feedback, 2026-11-08).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

    from blueprint.runner import Run

SURVEY = "docs/blueprint/survey.md"
PROPOSALS = "docs/blueprint/proposals"
FRICTION_KINDS = ("engine-defect", "template-ergonomics", "harness", "agent-mistake")


def non_yes(survey: str) -> list[str]:
    """The ids of the survey table rows whose answer is not `yes`."""
    ids = []
    for line in survey.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and cells[0] not in {"id", ""} and not set(cells[0]) <= {"-"} and cells[2] != "yes":
            ids.append(cells[0])
    return ids


def block(repo: Path, run: Run, today: date, beads: list[str], friction: list[str]) -> str | None:
    """The relay block, or None when the run left no survey to relay."""
    survey = repo / SURVEY
    if not survey.is_file():
        return None
    proposals = sorted(p.relative_to(repo).as_posix() for p in (repo / PROPOSALS).glob("*") if p.is_file())
    pairs = [b.replace("=", ": ", 1) for b in beads]
    notes = [f.replace("=", ": ", 1) for f in friction]
    return "\n".join(
        [
            f"Blueprint run on {repo.name} ({today.isoformat()}, checkpoint set {run.set_hash}): improve blueprint from it.",
            f"Survey: {survey} (non-yes rows: {', '.join(non_yes(survey.read_text(encoding='utf-8'))) or 'none'})",
            f"Beads filed in the shelf: {'; '.join(pairs) or 'none'}",
            f"Profile drafts: {', '.join(proposals) or 'none'}",
            f"Friction no checkpoint covers: {'; '.join(notes) or 'none'}",
        ]
    )
