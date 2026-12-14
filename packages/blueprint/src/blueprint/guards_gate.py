"""The `size` and `protected` gate steps, each rendered only when the repo declares its data (`blueprint gate render`).

`size` runs when the Python stack's pyproject.toml has `[tool.shelf-size]` (`blueprint.size`); `protected` runs when
`.config/blueprint.toml` has `[[protected]]` (`blueprint.protected`). A repo that declares neither gets no step, no recipe and no part,
so nothing changes for it. Both run as `python -I -m blueprint.<name>` in the repo's environment.
"""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import config, values
from blueprint.model import toml_table

if TYPE_CHECKING:
    from pathlib import Path

SIZE, SIZE_ALL, PROTECTED = "size", "size-all", "protected"
_HEADER = (
    "# Rendered by `blueprint gate render` -- never edit; a recipe of the same name in the repo's justfile replaces it\n"
    "# only through a declared override (gate.recipe-shadowing).\n"
)
_SIZE = """# Python files and functions stay under the caps of [tool.shelf-size] (source lines: no blanks, comments or docstrings).
# `size` reads the files changed against the upstream (every tracked one when that cannot be told); an old oversized file is no baseline.
[group('gate')]
size:
    uv run python -I -m blueprint.size --repo {{ justfile_directory() }}

# `size` over every tracked Python file (the release gate's form).
[group('gate')]
size-all:
    uv run python -I -m blueprint.size --repo {{ justfile_directory() }} --all
"""
_PROTECTED = (
    "# No file that judges the agent's work ([[protected]] in .config/blueprint.toml, and that file itself, as it was at the base) is in\n"
    "# the change since the upstream merge-base, unless the owner names it in BLUEPRINT_PROTECTED_APPROVED. Unknown change set fails.\n"
    "[group('gate')]\n"
    "protected:\n"
    "    uv run python -I -m blueprint.protected --repo {{ justfile_directory() }} "
    "--approved {{ quote(env('BLUEPRINT_PROTECTED_APPROVED', '')) }}\n"
)


def has_size(repo: Path, *, pyproject_text: str | None = None) -> bool:
    """Whether the Python stack's pyproject.toml declares `[tool.shelf-size]`."""
    manifest = config.manifest(repo)
    if pyproject_text is None and not manifest.is_file():
        return False
    text = manifest.read_text(encoding="utf-8") if pyproject_text is None else pyproject_text
    return bool(toml_table(tomllib.loads(text), "tool", "shelf-size"))


def steps(repo: Path, *, pyproject_text: str | None = None) -> tuple[str, ...]:
    """The steps this repo's declared data call for, in a fixed order."""
    return (*((SIZE,) if has_size(repo, pyproject_text=pyproject_text) else ()), *((PROTECTED,) if values.protected_paths(repo) else ()))


def render(repo: Path, *, pyproject_text: str | None = None) -> str | None:
    """The part's text, or None when the repo declares neither."""
    wanted = steps(repo, pyproject_text=pyproject_text)
    if not wanted:
        return None
    return _HEADER + "\n".join(text for step, text in ((SIZE, _SIZE), (PROTECTED, _PROTECTED)) if step in wanted)
