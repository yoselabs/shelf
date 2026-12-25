from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import config, gate_py, values
from blueprint.gate_step import RENDERED_HEADER, Part, Step
from blueprint.model import toml_table

if TYPE_CHECKING:
    from pathlib import Path

SIZE, SIZE_ALL, PROTECTED = "size", "size-all", "protected"
_SIZE_DOC = (
    "# Python files and functions stay under the caps of [tool.shelf-size] (source lines: no blanks, comments or docstrings).",
    (
        "# `size` reads the files changed against the upstream (every tracked one when that cannot be told); "
        "an old oversized file is no baseline."
    ),
)
_APPROVED = "--approved {{ quote(env('BLUEPRINT_PROTECTED_APPROVED', '')) }}"
_PROTECTED_DOC = (
    "# No file that judges the agent's work ([[protected]] in .config/blueprint.toml, and that file itself, as it was at the base) is in",
    "# the change since the upstream merge-base, unless the owner names it in BLUEPRINT_PROTECTED_APPROVED. Unknown change set fails.",
)


def has_size(repo: Path, *, pyproject_text: str | None = None) -> bool:
    manifest = config.manifest(repo)
    if pyproject_text is None and not manifest.is_file():
        return False
    text = manifest.read_text(encoding="utf-8") if pyproject_text is None else pyproject_text
    return bool(toml_table(tomllib.loads(text), "tool", "shelf-size"))


def steps(repo: Path, *, pyproject_text: str | None = None) -> tuple[Step, ...]:
    size_run = (f"{gate_py.ENGINE} blueprint.size --repo {{{{ justfile_directory() }}}}",)
    whole = Step(SIZE_ALL, (f"{size_run[0]} --all",), ("# `size` over every tracked Python file (the release gate's form).",))
    protected = (f"{gate_py.ENGINE} blueprint.protected --repo {{{{ justfile_directory() }}}} {_APPROVED}",)
    return (
        *((Step(SIZE, size_run, _SIZE_DOC, whole=whole),) if has_size(repo, pyproject_text=pyproject_text) else ()),
        *((Step(PROTECTED, protected, _PROTECTED_DOC),) if values.protected_paths(repo) else ()),
    )


def part(repo: Path, *, pyproject_text: str | None = None) -> Part | None:
    wanted = steps(repo, pyproject_text=pyproject_text)
    return Part("guards.just", RENDERED_HEADER, wanted) if wanted else None
