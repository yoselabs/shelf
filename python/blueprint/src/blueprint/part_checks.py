from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from blueprint import gate_test, node_gate, projects, python_gate
from blueprint.engine import ownership
from blueprint.model_walk import walk_cache
from blueprint.profile import load_state, python_stack_folder
from blueprint.stacks.node.tools import node_commands as node_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from blueprint.engine.ownership import Part

JOBS = ("lint", "types", "tests", "coverage minimum", "architecture", "unused code")


@dataclass(frozen=True)
class PartCheck:
    part: Part
    job: str
    state: Literal["in place", "missing", "unknown"]
    evidence: str = ""
    folder: str = ""


def _node_part_jobs(repo: Path, part: Part, plans: tuple[node_gate.NodePlan, ...]) -> tuple[PartCheck, ...]:
    plan = next((plan for plan in plans if plan.folder == part.folder), None)
    if plan is None:
        plan = next((plan for plan in plans if part.workspace and plan.folder == part.workspace), None)
    if plan is None:
        return tuple(PartCheck(part, job, "missing") for job in JOBS)
    slots = {step.rsplit("::", 1)[-1].removeprefix("ui-"): step for step in plan.steps}
    out = []
    for job, slot in zip(JOBS, ("lint", "types", "test", "test", "arch", "deps"), strict=True):
        if job == "types" and plan.folder != part.folder:
            out.append(PartCheck(part, job, "unknown", slots.get(slot, ""), plan.folder))
            continue
        present = slot in slots
        if job == "coverage minimum":
            present = present and node_gate.test_coverage(repo, repo / plan.folder, plan.lock_folder)
        folder = plan.folder
        if job == "unused code" and present:
            unused = node_gate.unused_code_folder(repo, repo / plan.folder, plan.lock_folder)
            if unused is not None:
                folder = unused.relative_to(repo).as_posix()
        out.append(PartCheck(part, job, "in place" if present else "missing", slots[slot] if present else "", folder))
    return tuple(out)


def _python_part_jobs(repo: Path, part: Part, folders: list[str]) -> tuple[PartCheck, ...]:
    folder = part.folder if part.folder in folders else part.workspace
    if folder not in folders or (len(folders) == 1 and folder != python_stack_folder(repo)):
        return tuple(PartCheck(part, job, "unknown") for job in JOBS)
    index = folders.index(folder) + 1
    text = python_gate.template(repo, folder, index, Path(python_gate.__file__).with_name("just"))
    recipes = set(re.findall(r"(?m)^([\w-]+)(?:[ \t]+[^:\n]*)?:(?!=)", text))
    out = []
    for job, slot in zip(JOBS, ("lint-changed", "typecheck", "test", "test", "arch", "deps"), strict=True):
        step = python_gate.name(slot, index)
        present = step in recipes
        evidence = step
        if job == "coverage minimum":
            floor = gate_test.declared_floor(repo / folder)
            present = present and floor is not None
            evidence = f"{step}: coverage floor {floor}"
        out.append(PartCheck(part, job, "in place" if present else "missing", evidence if present else "", folder))
    return tuple(out)


def _part_job_rows(repo: Path, part: Part, plans: tuple[node_gate.NodePlan, ...], folders: list[str]) -> tuple[PartCheck, ...]:
    if part.language == node_tool.LANGUAGE:
        return _node_part_jobs(repo, part, plans)
    if part.language == uv_tool.LANGUAGE:
        return _python_part_jobs(repo, part, folders)
    return tuple(PartCheck(part, job, "unknown") for job in JOBS)


def report(repo: Path) -> tuple[PartCheck, ...]:
    with walk_cache():
        skip = load_state(repo).skip
        parts = ownership.parts(repo, projects.PROJECT_FILES, projects.workspaces, skip)
        plans = node_gate.plans(repo)
        folders = python_gate.folders(repo, skip)
        return tuple(
            row
            for part in sorted(parts, key=lambda part: (part.folder, part.language))
            for row in _part_job_rows(repo, part, plans, folders)
        )


def lines(repo: Path) -> tuple[str, ...]:
    return tuple(
        f"{row.part.folder} {row.part.language} {row.job}: {row.state}"
        + (f" ({row.evidence}" + (f" from {row.folder}" if row.folder != row.part.folder else "") + ")" if row.evidence else "")
        for row in report(repo)
    )
