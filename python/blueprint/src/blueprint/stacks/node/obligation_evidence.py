from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import gate_graph
from blueprint.engine.stack import JobEvidence
from blueprint.model import Context, Profile
from blueprint.model_walk import walk_memo
from blueprint.stacks.node.checked_files import checked_files
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.engine.ownership import Part
    from blueprint.gate_step import Step


@dataclass(frozen=True)
class _NodeObligationGate:
    gate: gate_graph.Gate | None


def execution_gate(repo: Path) -> gate_graph.Gate | None:
    memo = walk_memo()
    key = ("node-obligation-gate", repo)
    known = None if memo is None else memo.get(key)
    if isinstance(known, _NodeObligationGate):
        return known.gate
    gate = gate_graph.load(Context(repo, Profile("unknown", (), (), (), None)))
    if memo is not None:
        memo[key] = _NodeObligationGate(gate)
    return gate


def _node_obligation_reached(gate: gate_graph.Gate, name: str) -> bool:
    seen: set[str] = set()
    pending = ["check", "check-all"]
    while pending:
        recipe = pending.pop()
        if recipe in seen or recipe not in gate.recipes:
            continue
        if recipe == name:
            return True
        seen.add(recipe)
        pending.extend(gate.recipes[recipe].names)
    return False


def execution_evidence(gate: gate_graph.Gate | None, step: Step, job: str) -> JobEvidence | None:
    if gate is None:
        return None
    if gate.unread:
        return JobEvidence("unknown", gate.unread, step.owner or "")
    name = step.whole.name if job == "coverage minimum" and step.whole else step.name
    if not _node_obligation_reached(gate, name):
        return JobEvidence("missing", f"gate does not reach {name}", step.owner or "")
    if job == "coverage minimum" and not {"--coverage", "--all"} <= set(gate_graph.executable(gate.recipes[name].body).split()):
        return JobEvidence("missing", f"{name}: full-run coverage execution missing", step.owner or "")
    return None


def type_evidence(repo: Path, part: Part) -> JobEvidence | None:
    owed = {file for file in checked_files(repo, part, "lint") if file.endswith((".ts", ".tsx", ".mts", ".cts"))}
    try:
        missing = owed - set(checked_files(repo, part, "types"))
    except ValueError as error:
        return JobEvidence("unknown", str(error), part.folder)
    if missing:
        return JobEvidence("missing", "type program omits " + ", ".join(sorted(missing)), part.folder)
    return None


def coverage_evidence(repo: Path, part: Part, step: Step) -> JobEvidence:
    settings = resolve_settings(repo, part)
    if not settings.thresholds:
        return JobEvidence("missing", settings.coverage_evidence, part.folder)
    if step.whole is None:
        return JobEvidence("missing", f"full-run coverage step missing; {settings.coverage_evidence}", part.folder)
    return JobEvidence("in place", f"{step.name}: {settings.coverage_evidence}", part.folder)
