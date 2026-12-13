"""`blueprint plan`: the audit's findings as one plan, grouped by who fixes them (SKILL.md used to compose this by hand).

The owner's one yes covers `auto` and `agent`, never `owner` (each owner row is its own decision). Rows come in layer order, then
concern, then id; the facts still to classify follow, since they are the agent's to judge before the plan is shown.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import TYPE_CHECKING

from blueprint import facts, report, shelf_sources
from blueprint.migration import Entry, MigrationPlan
from blueprint.model import FixedBy

if TYPE_CHECKING:
    from blueprint.runner import Row, Run

_KINDS = (FixedBy.AUTO, FixedBy.AGENT, FixedBy.OWNER)
_MAX_ASKS = 3


def _layer_rank(row: Row) -> int:
    order = list(report.LAYER_TITLES)
    return order.index(row.layer) if row.layer in order else len(order)


def groups(run: Run) -> dict[FixedBy, list[Row]]:
    """Every row that is not passing and has a remediation, by fixer, each list in layer, concern, id order."""
    bad = sorted((r for r in run.rows if r.verdict.is_bad), key=lambda r: (_layer_rank(r), r.concern, r.id))
    return {kind: [r for r in bad if r.fixed_by is kind] for kind in _KINDS}


def pending(run: Run) -> list[str]:
    """The facts and evidence still awaiting the agent's judgement."""
    p = run.profile
    return facts.to_classify(p.facts, p.evidence, p.classified, p.rejected)


def _item(row: Row) -> dict[str, str]:
    return {
        "id": row.id,
        "concern": row.concern,
        "layer": row.layer,
        "evidence": row.evidence,
        "remediation": row.remediation,
        "blueprint_gap": str(row.blueprint_gap).lower(),
    }


def build(run: Run, entries: list[Entry], *, target: str | None = None, projects: tuple[str, ...] | None = None) -> MigrationPlan:
    """Keep supplied entries in review order; the live planner supplies no entries until discovery is implemented."""
    scope = projects if projects is not None else tuple(sorted({folder for _, folder in run.profile.stack_roots})) or (".",)
    return MigrationPlan(run, target if target is not None else shelf_sources.snapshot_tag(), scope, tuple(entries))


def as_json(value: Run | MigrationPlan) -> str:
    proposal = value if isinstance(value, MigrationPlan) else None
    run = value.run if isinstance(value, MigrationPlan) else value
    grouped = groups(run)
    data = {kind.value: [_item(r) for r in grouped[kind]] for kind in _KINDS}
    notices = {"notices": run.notices} if run.notices else {}
    migration = (
        {
            "target": proposal.target,
            "projects": proposal.projects,
            "entries": [asdict(entry) for entry in proposal.entries],
            "blockers": [asdict(entry) for entry in proposal.blockers],
            "digest": proposal.digest,
        }
        if proposal is not None and proposal.entries
        else {}
    )
    return json.dumps({**data, **notices, "to_classify": pending(run), "set_hash": run.set_hash, **migration}, indent=2, ensure_ascii=False)


_ABOUT = {
    FixedBy.AUTO: "run the engine's remediation as written, after the owner's yes",
    FixedBy.AGENT: "do them or delegate one worker per concern, after the owner's yes",
    FixedBy.OWNER: "one decision per row, asked for that row by name, your default worded so a plain yes accepts it",
}


def text(value: Run | MigrationPlan) -> str:
    """The summary table, then the rows by fixer, the facts to classify, and the owner's decisions (at most three asked at once)."""
    proposal = value if isinstance(value, MigrationPlan) else None
    run = value.run if isinstance(value, MigrationPlan) else value
    grouped = groups(run)
    out = [f"plan: checkpoint set `{run.set_hash}`", "", report.summary(run), ""]
    if run.notices:
        out += [f"note: {n}" for n in run.notices] + [""]
    for kind in _KINDS:
        rows = grouped[kind]
        out.append(f"{kind.value} ({len(rows)}): {_ABOUT[kind]}")
        for r in rows:
            gap = " [blueprint gap: no standard for this yet, say so and push to close it]" if r.blueprint_gap else ""
            out.append(f"- `{r.id}`{gap}: {report.clip(r.evidence, 160)} -> {report.clip(r.remediation, 240) or 'none given'}")
        out.append("" if rows else "- none\n")
    waiting = pending(run)
    out.append(f"to classify ({len(waiting)}): judge each before showing the plan (`[[profile.classified]]` or `[[profile.rejected]]`)")
    out += [f"- {p}" for p in waiting] or ["- none"]
    asks = grouped[FixedBy.OWNER]
    out += ["", f"need from the owner: {len(asks)} (ask at most {_MAX_ASKS} at once, each with your default)"]
    out += [f"- `{r.id}`" for r in asks[:_MAX_ASKS]] or ["- none"]
    if proposal is not None and proposal.entries:
        out += [
            "",
            f"migration: {proposal.target} (digest `{proposal.digest}`)",
            f"projects: {', '.join(proposal.projects)}",
            f"entries ({len(proposal.entries)}):",
        ]
        for entry in proposal.entries:
            out += [
                f"- `{entry.id}` ({entry.kind}, {entry.status}) project `{entry.project}`",
                (
                    f"  file `{entry.file}`, selector `{entry.selector}`: {json.dumps(entry.before, ensure_ascii=False)} -> "
                    f"{json.dumps(entry.after, ensure_ascii=False)}"
                ),
                f"  reason: {entry.reason}",
                f"  decision `{entry.decision_id}`, requires approval: {str(entry.requires_approval).lower()}",
            ]
        out += ["", f"blockers ({len(proposal.blockers)}):"]
        out += [f"- `{entry.id}`: decision `{entry.decision_id}` — {entry.reason}" for entry in proposal.blockers] or ["- none"]
    return "\n".join(out)
