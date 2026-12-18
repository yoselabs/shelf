"""`blueprint plan`: the audit's findings as one plan, grouped by who fixes them (SKILL.md used to compose this by hand).

The owner's one yes covers `auto` and `agent`, never `owner` (each owner row is its own decision). Rows come in layer order, then
concern, then id; the facts still to classify follow, since they are the agent's to judge before the plan is shown.
"""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from typing import TYPE_CHECKING

from blueprint import facts, report, shelf_discovery, shelf_sources
from blueprint.migration import Entry, MigrationPlan
from blueprint.migration_snapshot import supports
from blueprint.model import FixedBy

if TYPE_CHECKING:
    from pathlib import Path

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


def build(
    run: Run,
    entries: list[Entry] | None = None,
    *,
    target: str | None = None,
    projects: tuple[str, ...] | None = None,
    repo: Path | None = None,
) -> MigrationPlan:
    """Keep supplied entries, or discover a live proposal and capture its original manifest bytes."""
    scope = projects if projects is not None else tuple(sorted({folder for _, folder in run.profile.stack_folders})) or (".",)
    tag = target if target is not None else shelf_sources.snapshot_tag()
    discovered = shelf_discovery.discover_snapshot(repo, tag) if repo is not None else None
    if entries is not None:
        proposed = list(entries)
    elif discovered is not None:
        proposed = list(discovered.entries)
    else:
        message = "discovery requires a repository"
        raise TypeError(message)
    snapshots = tuple((snapshot.file, snapshot.data) for snapshot in discovered.snapshots) if discovered is not None else ()
    identities = tuple((snapshot.file, snapshot.identity) for snapshot in discovered.snapshots) if discovered is not None else ()
    if discovered is not None:
        proposed = _scoped_entries(proposed, scope)
        proposed = [
            replace(entry, status="blocked", reason=f"{entry.reason}; needs_manual: unsupported edit")
            if entry.status == "ready" and not supports(entry, tag, dict(snapshots).get(entry.file, b""))
            else entry
            for entry in proposed
        ]
        blocked = {entry.decision_id for entry in proposed if entry.status == "blocked"}
        proposed = [
            replace(entry, status="blocked", reason=f"{entry.reason}; blocked by unresolved decision {entry.decision_id}")
            if entry.status == "ready" and entry.decision_id in blocked
            else entry
            for entry in proposed
        ]
        if proposed:
            proposed.append(
                Entry(
                    id="release-impact",
                    project=".",
                    kind="runtime",
                    file="",
                    selector="release-impact",
                    before=None,
                    after=None,
                    reason="release impact unknown: no packaged release inventory",
                    requires_approval=False,
                    decision_id="release-impact",
                    status="informational",
                )
            )
    policy = (
        json.dumps(
            {"url": shelf_sources.canonical_url(), "renamed": shelf_sources.renamed(), "removed": shelf_sources.removed()},
            sort_keys=True,
        )
        if discovered is not None
        else ""
    )
    return MigrationPlan(run, tag, scope, tuple(proposed), snapshots, identities, policy)


def _scoped_entries(entries: list[Entry], scope: tuple[str, ...]) -> list[Entry]:
    outside = {entry.decision_id for entry in entries if "." not in scope and entry.project not in scope}
    return [
        replace(entry, status="blocked", reason=f"{entry.reason}; decision spans projects outside the scope")
        if entry.decision_id in outside
        else entry
        for entry in entries
        if "." in scope or entry.project in scope
    ]


def _approvable(proposal: MigrationPlan) -> bool:
    return not proposal.blockers and any(entry.requires_approval and entry.status == "ready" for entry in proposal.entries)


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
            **({"digest": proposal.digest} if _approvable(proposal) else {}),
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
    asks = [row.id for row in grouped[FixedBy.OWNER]]
    if proposal is not None and _approvable(proposal):
        asks += list(dict.fromkeys(entry.decision_id for entry in proposal.entries if entry.requires_approval and entry.status == "ready"))
    out += ["", f"need from the owner: {len(asks)} (ask at most {_MAX_ASKS} at once, each with your default)"]
    out += [f"- `{decision}`" for decision in asks[:_MAX_ASKS]] or ["- none"]
    if proposal is not None and proposal.entries:
        approval = f"digest `{proposal.digest}`" if _approvable(proposal) else "blocked: nothing to approve"
        out += [
            "",
            f"migration: {proposal.target} ({approval})",
            *(["approve with blueprint apply --approve <digest of bare blueprint>"] if _approvable(proposal) else []),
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
