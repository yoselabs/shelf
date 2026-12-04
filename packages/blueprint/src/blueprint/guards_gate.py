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
_SIZE = f"""# Python files and functions stay under the caps of [tool.shelf-size] (source lines: no blanks, comments or docstrings). `size` reads the
# files changed against the upstream (every tracked one when that cannot be told); an old oversized file is no baseline to excuse.
[group('gate')]
size:
    uv run python -I -m blueprint.size --repo {{{{ justfile_directory() }}}}

# `size` over every tracked Python file (the release gate's form).
[group('gate')]
size-all:
    uv run python -I -m blueprint.size --repo {{{{ justfile_directory() }}}} --scope all
"""
_PROTECTED = """# No file that judges the agent's work ([[protected]] in .config/blueprint.toml, and that file itself) is in the change since the upstream
# merge-base, unless the owner names it in BLUEPRINT_PROTECTED_APPROVED. Git unable to say what changed fails the step.
[group('gate')]
protected:
    uv run python -I -m blueprint.protected --repo {{ justfile_directory() }}
"""


def has_size(repo: Path) -> bool:
    """Whether the Python stack's pyproject.toml declares `[tool.shelf-size]`."""
    try:
        data = tomllib.loads(config.manifest(repo).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return bool(toml_table(data, "tool", "shelf-size"))


def steps(repo: Path) -> tuple[str, ...]:
    """The steps this repo's declared data call for, in a fixed order."""
    return (*((SIZE,) if has_size(repo) else ()), *((PROTECTED,) if values.protected_paths(repo) else ()))


def render(repo: Path) -> str | None:
    """The part's text, or None when the repo declares neither."""
    wanted = steps(repo)
    if not wanted:
        return None
    return _HEADER + "\n".join(text for step, text in ((SIZE, _SIZE), (PROTECTED, _PROTECTED)) if step in wanted)
