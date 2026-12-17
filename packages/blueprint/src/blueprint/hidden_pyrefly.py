"""What pyrefly keeps out of the type gate: `project-excludes`, files no `project-includes` entry reaches, `# pyrefly: ignore-errors`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.hidden_common import Hider, as_table, gap, join, norm, read_toml, strings
from blueprint.stdlib_shadow import tracked_python

if TYPE_CHECKING:
    from pathlib import Path

HEADER = r"pyrefly:[[:space:]]*ignore-errors"


def hiders(repo: Path, folder: str, tool: dict[str, object]) -> list[Hider]:
    """`tool` is the `[tool]` table of the folder's pyproject; `pyrefly.toml` and `[tool.pyrefly]` are merged, the pyproject last."""
    pyrefly = {**as_table(read_toml(repo / folder / "pyrefly.toml")), **as_table(tool.get("pyrefly"))}
    out = [Hider("pyrefly project-excludes", join(norm(g), folder)) for g in strings(pyrefly.get("project-excludes"))]
    if includes := strings(pyrefly.get("project-includes")):
        prefix = "" if folder == "." else f"{folder}/"
        files = [p.removeprefix(prefix) for p in tracked_python(repo) if p.startswith(prefix)]
        out += [Hider("pyrefly project-includes does not reach it", g) for g in gap(includes, files, folder)]
    return out
