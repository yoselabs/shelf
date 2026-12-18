"""pyrefly: what it keeps out of the type gate (`project-excludes`, files no `project-includes` reaches, `# pyrefly: ignore-errors`)."""

from __future__ import annotations

from blueprint.config_at import as_table, gap, join, norm, read_toml, strings
from blueprint.stdlib_shadow import tracked_python
from blueprint.tools.base import At, Hider, Tool

FILE = "pyrefly.toml"


def _hidden_pyrefly(at: At) -> list[Hider]:
    """The pyrefly file and `[tool.pyrefly]` are merged, the pyproject last."""
    pyrefly = {**as_table(read_toml(at.repo / at.folder / FILE)), **as_table(at.tool.get("pyrefly"))}
    out = [Hider("pyrefly project-excludes", join(norm(g), at.folder)) for g in strings(pyrefly.get("project-excludes"))]
    if includes := strings(pyrefly.get("project-includes")):
        prefix = "" if at.folder == "." else f"{at.folder}/"
        files = [p.removeprefix(prefix) for p in tracked_python(at.repo) if p.startswith(prefix)]
        out += [Hider("pyrefly project-includes does not reach it", g) for g in gap(includes, files, at.folder)]
    return out


TOOL = Tool(id="pyrefly", language="python", header=r"pyrefly:[[:space:]]*ignore-errors", hidden=_hidden_pyrefly)
