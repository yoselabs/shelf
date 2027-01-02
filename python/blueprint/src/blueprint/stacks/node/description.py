from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from blueprint.engine.stack import JobEvidence, StackDescription
from blueprint.gate_step import Step
from blueprint.stacks.node import coverage_floors, discovery, node_gate
from blueprint.stacks.node.checked_files import checked_files
from blueprint.stacks.node.obligation_evidence import (
    coverage_evidence,
    embedded_evidence,
    execution_evidence,
    execution_gate,
    type_evidence,
)
from blueprint.stacks.node.part_scope import packaged
from blueprint.stacks.node.settings import resolve_settings

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.engine.ownership import Part

_NODE_JOBS = dict(
    zip(
        ("lint", "types", "tests", "coverage minimum", "architecture", "unused code"),
        ("lint", "types", "test", "test", "arch", "deps"),
        strict=True,
    ),
)


def _node_description_plan(repo: Path, part: Part, parts: tuple[Part, ...]) -> tuple[Step, ...]:
    plan = next((p for p in node_gate.plans(repo, parts=parts) if p.folder == part.folder), None)
    if plan is None:
        return ()
    return tuple(
        Step(name, owner=plan.folder, whole=Step(plan.whole[name], owner=plan.folder) if name in plan.whole else None)
        for name in plan.steps
    )


def _node_description_inspect(job: str, repo: Path, part: Part, steps: tuple[Step, ...]) -> JobEvidence | None:
    if not packaged(repo, part):
        return embedded_evidence(repo, part) if job == "embedded-script-lint" else None
    if job == "embedded-script-lint":
        return None
    if (
        job in {"tests", "coverage minimum"}
        and not coverage_floors.workspace_run(repo, part.folder)
        and not checked_files(repo, part, "tests")
    ):
        return JobEvidence("missing", "no test files in this part", part.folder)
    return _package_evidence(job, repo, part, steps)


def _package_evidence(job: str, repo: Path, part: Part, steps: tuple[Step, ...]) -> JobEvidence:
    slots = {step.name.rsplit("::", 1)[-1].removeprefix("ui-"): step for step in steps}
    step = slots.get(_NODE_JOBS[job])
    config = resolve_settings(repo, part).configs.get(job) if job == "types" else None
    missing_types = job == "types" and (config is None or config.origin != "local")
    if step is None or missing_types:
        evidence = "missing own TypeScript settings (tsconfig.json)" if missing_types else ""
        return JobEvidence("missing", evidence, folder=part.folder if job == "types" else "")
    folder = step.owner or part.folder
    if folder != part.folder:
        return JobEvidence("missing", folder=part.folder)
    if job == "coverage minimum":
        observed = coverage_evidence(repo, part, step)
        return observed if observed.state != "in place" else execution_evidence(execution_gate(repo), step, job) or observed
    if observed := execution_evidence(execution_gate(repo), step, job):
        return observed
    if job == "types" and (observed := type_evidence(repo, part)):
        return observed
    if job == "unused code":
        config = resolve_settings(repo, part).configs.get(job)
        folder = config.base if config else folder
    return JobEvidence("in place", step.name, folder)


def description() -> StackDescription:
    return StackDescription(
        (discovery.PROJECT_FILE,),
        discovery.workspaces,
        {job: partial(_node_description_inspect, job) for job in (*_NODE_JOBS, "embedded-script-lint")},
        _node_description_plan,
        resolve_settings,
        {job: f"stack.node.obligation.{job.replace(' ', '-')}" for job in (*_NODE_JOBS, "embedded-script-lint")},
        ("stack.node.dependencies",),
    )
