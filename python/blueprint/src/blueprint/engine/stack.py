from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from blueprint.engine import ownership
from blueprint.model_walk import walk_cache

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

    from blueprint.engine.ownership import Part, ProjectFile
    from blueprint.gate_step import Step
    from blueprint.project_roots import Workspace


@dataclass(frozen=True)
class JobEvidence:
    state: Literal["in place", "missing", "unknown"]
    evidence: str = ""
    folder: str = ""


@dataclass(frozen=True)
class StackDescription:
    project_files: tuple[ProjectFile, ...]
    workspace_reader: Callable[[Path], dict[str, Workspace]]
    inspectors: Mapping[str, Callable[[Path, Part, tuple[Step, ...]], JobEvidence | None]]
    plan: Callable[[Path, Part, tuple[Part, ...]], tuple[Step, ...]]
    settings: Callable[[Path, Part], Mapping[str, str]]
    obligations: Mapping[str, str] = field(default_factory=dict)
    replaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class StackPart:
    part: Part
    steps: tuple[Step, ...]
    settings: Mapping[str, str]
    jobs: Mapping[str, JobEvidence]


@walk_cache()
def describe(
    repo: Path,
    stack: StackDescription,
    skip: tuple[str, ...] = (),
    declared: tuple[Part, ...] = (),
) -> tuple[StackPart, ...]:
    parts = ownership.parts(repo, stack.project_files, stack.workspace_reader, skip, declared)
    out = []
    for part in parts:
        steps = stack.plan(repo, part, parts)
        out.append(
            StackPart(
                part,
                steps,
                stack.settings(repo, part),
                {job: evidence for job, inspect in stack.inspectors.items() if (evidence := inspect(repo, part, steps)) is not None},
            ),
        )
    return tuple(out)
