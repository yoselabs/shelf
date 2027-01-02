from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from blueprint import approvals, exception_records, gate_test, projects, python_gate, stack_descriptions
from blueprint.engine import ownership
from blueprint.engine.stack import describe
from blueprint.model import Context, Sub, failing, passing
from blueprint.model_walk import walk_cache, walk_memo
from blueprint.profile import load_state, python_stack_folder
from blueprint.sample_data import position
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from datetime import date

    from blueprint.engine.ownership import Part
    from blueprint.engine.stack import StackDescription
    from blueprint.profile import State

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


def _described_part_checks(repo: Path, supplied: tuple[StackDescription, ...], state: State) -> list[PartCheck]:
    return [
        PartCheck(view.part, job, value.state, value.evidence, value.folder)
        for stack in supplied
        for view in describe(
            repo,
            stack,
            state.skip,
            tuple(
                ownership.Part(m.path, m.stack, "") for m in state.modules if m.stack in {marker.language for marker in stack.project_files}
            ),
        )
        for job, value in view.jobs.items()
    ]


def report(repo: Path, *, descriptions: tuple[StackDescription, ...] | None = None) -> tuple[PartCheck, ...]:
    with walk_cache():
        state = load_state(repo)
        skip = state.skip
        supplied = stack_descriptions.descriptions() if descriptions is None else descriptions
        languages = {marker.language for stack in supplied for marker in stack.project_files}
        parts = ownership.parts(
            repo,
            tuple(marker for marker in projects.PROJECT_FILES if marker.language not in languages),
            projects.workspaces,
            skip,
        )
        roots = (".", *(manifest.folder for manifest in ownership.manifests(repo, projects.PROJECT_FILES, skip)))
        folders = python_gate.folders(repo, skip)
        rows = _described_part_checks(repo, supplied, state)
        rows.extend(
            row
            for part in sorted(parts, key=lambda part: (part.folder, part.language))
            if part.language not in languages and position(part.folder, roots) is None
            for row in _part_job_rows(repo, part, folders)
        )
        return tuple(sorted(rows, key=lambda row: (row.part.folder, row.part.language)))


def lines(repo: Path, *, today: date | None = None) -> tuple[str, ...]:
    with walk_cache():
        supplied = stack_descriptions.descriptions()
        ids = _obligation_ids(supplied)
        overrides = load_state(repo).overrides
        today = today or approvals.local_today()
        accepted = exception_records.accepted_overrides(repo, today)
        return tuple(
            f"{row.part.folder} {row.part.language} {row.job}: "
            + (
                "not applying"
                if row.state != "in place"
                and any(
                    o.id == ids.get((row.part.language, row.job))
                    and o.project == row.part.folder
                    and not o.scope
                    and o.problem(today) is None
                    and (o.id, o.project) in accepted
                    for o in overrides
                )
                else row.state
            )
            + (f" ({row.evidence}" + (f" from {row.folder}" if row.folder != row.part.folder else "") + ")" if row.evidence else "")
            for row in report(repo, descriptions=supplied)
        )


def _obligation_ids(supplied: tuple[StackDescription, ...]) -> dict[tuple[str, str], str]:
    return {
        (marker.language, job): identifier
        for stack in supplied
        for marker in stack.project_files
        for job, identifier in stack.obligations.items()
    }


def obligations(repo: Path, *, context: Context | None = None, descriptions: tuple[StackDescription, ...] | None = None) -> list[Sub]:
    with walk_cache():
        if context is not None:
            memo = walk_memo()
            if memo is not None:
                memo["part-inspection-context", repo] = context
        supplied = stack_descriptions.descriptions() if descriptions is None else descriptions
        ids = _obligation_ids(supplied)
        return [
            Sub(
                f"stack/{row.part.language}",
                ids[row.part.language, row.job],
                f"{row.job}: the part has its owed check",
                passing(row.evidence or f"{row.job}: in place")
                if row.state == "in place"
                else failing(
                    f"{row.job}: {row.state}" + (f"; {row.evidence}" if row.evidence else ""),
                    f"set up and run {row.job} for {row.part.folder}, or ask the owner for a project and job override",
                ),
                project=row.part.folder,
            )
            for row in _described_part_checks(repo, supplied, load_state(repo))
            if (row.part.language, row.job) in ids
        ]
