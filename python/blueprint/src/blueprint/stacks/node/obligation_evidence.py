from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import gate_graph
from blueprint.engine.stack import JobEvidence
from blueprint.model import Context, Profile
from blueprint.model_walk import walk_memo
from blueprint.stacks.node import coverage_floors, gate_js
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
    context = None if memo is None else memo.get(("part-inspection-context", repo))
    gate = gate_graph.load(context if isinstance(context, Context) else Context(repo, Profile("unknown", (), (), (), None)))
    if memo is not None:
        memo[key] = _NodeObligationGate(gate)
    return gate


def embedded_evidence(repo: Path, part: Part) -> JobEvidence:
    gate = execution_gate(repo)
    if gate is None or gate.unread:
        return JobEvidence("missing", gate.unread if gate else "gate missing", part.folder)
    for start, name in (("check", "js-lint"), ("check-all", "js-lint-all")):
        if not _node_obligation_reached(gate, name, (start,)):
            return JobEvidence("missing", f"{start} does not reach {name}", part.folder)
    if "blueprint gate js-lint" not in gate_graph.executable(gate.recipes["js-lint"].body):
        return JobEvidence("missing", "js-lint does not run the embedded-script linter", part.folder)
    if ("js-lint", ("all",)) not in gate.recipes["js-lint-all"].calls:
        return JobEvidence("missing", "js-lint-all does not run js-lint with all files", part.folder)
    owed = checked_files(repo, part, "lint")
    missing = set(owed) - set(gate_js.loose_from(repo, list(owed)) or ())
    if missing:
        return JobEvidence("missing", "js-lint omits " + ", ".join(sorted(missing)), part.folder)
    return JobEvidence("in place", "js-lint and js-lint-all cover the part's files", part.folder)


def _node_obligation_reached(gate: gate_graph.Gate, name: str, starts: tuple[str, ...] = ("check", "check-all")) -> bool:
    seen: set[str] = set()
    pending = list(starts)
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
    if not settings.has_minimum:
        return JobEvidence("missing", settings.coverage_evidence, part.folder)
    if step.whole is None:
        return JobEvidence("missing", f"full-run coverage step missing; {settings.coverage_evidence}", part.folder)
    if why := coverage_floors.problem(repo):
        return JobEvidence("missing", why, part.folder)
    if why := coverage_floors.measurement_problem(repo, part.folder):
        return JobEvidence("missing", why, part.folder)
    floor = coverage_floors.evidence(repo, part.folder, settings.thresholds)
    return JobEvidence("in place", f"{step.name}: {settings.coverage_evidence}" + (f"; {floor}" if floor else ""), part.folder)
