from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from blueprint import gate_test, projects, python_gate, stack_descriptions
from blueprint.engine import ownership
from blueprint.engine.stack import describe
from blueprint.model_walk import walk_cache
from blueprint.profile import load_state, python_stack_folder
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from blueprint.engine.ownership import Part
    from blueprint.engine.stack import StackDescription

JOBS = ("lint", "types", "tests", "coverage minimum", "architecture", "unused code")


@dataclass(frozen=True)
class PartCheck:
    part: Part
    job: str
    state: Literal["in place", "missing", "unknown"]
    evidence: str = ""
    folder: str = ""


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


def _part_job_rows(repo: Path, part: Part, folders: list[str]) -> tuple[PartCheck, ...]:
    if part.language == uv_tool.LANGUAGE:
        return _python_part_jobs(repo, part, folders)
    return tuple(PartCheck(part, job, "unknown") for job in JOBS)


def report(repo: Path, *, descriptions: tuple[StackDescription, ...] | None = None) -> tuple[PartCheck, ...]:
    with walk_cache():
        state = load_state(repo)
        skip = state.skip
        supplied = stack_descriptions.descriptions() if descriptions is None else descriptions
        languages = {marker.language for stack in supplied for marker in stack.project_files}
        parts = ownership.parts(repo, projects.PROJECT_FILES, projects.workspaces, skip)
        folders = python_gate.folders(repo, skip)
        rows = [
            PartCheck(view.part, job, value.state, value.evidence, value.folder)
            for stack in supplied
            for view in describe(
                repo,
                stack,
                skip,
                tuple(
                    ownership.Part(m.path, m.stack, "")
                    for m in state.modules
                    if m.stack in {marker.language for marker in stack.project_files}
                ),
            )
            for job, value in view.jobs.items()
        ]
        rows.extend(
            row
            for part in sorted(parts, key=lambda part: (part.folder, part.language))
            if part.language not in languages
            for row in _part_job_rows(repo, part, folders)
        )
        return tuple(sorted(rows, key=lambda row: (row.part.folder, row.part.language)))


def lines(repo: Path) -> tuple[str, ...]:
    return tuple(
        f"{row.part.folder} {row.part.language} {row.job}: {row.state}"
        + (f" ({row.evidence}" + (f" from {row.folder}" if row.folder != row.part.folder else "") + ")" if row.evidence else "")
        for row in report(repo)
    )
