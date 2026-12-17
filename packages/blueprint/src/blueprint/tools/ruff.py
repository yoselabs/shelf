"""ruff: what it keeps out of lint and format (its exclude lists, `per-file-ignores` of `ALL`, a bare `# ruff: noqa` header)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.config_at import as_table, join, norm, read_toml, strings
from blueprint.tools.base import At, Hider, Tool

if TYPE_CHECKING:
    from collections.abc import Callable

# ruff reads the first of these that is a config, and that one whole, never a merge (probed with `ruff check --show-settings`).
FILES = (".ruff.toml", "ruff.toml", "pyproject.toml")


@dataclass(frozen=True)
class Resolved:
    """The file ruff reads for a folder and the ruff settings in it."""

    source: str
    settings: dict[str, object]


def resolve(load: Callable[[str], dict[str, object] | None]) -> Resolved | None:
    """The config ruff uses in a folder. `load(name)` gives a file's parsed TOML, or None when the folder has no such file.

    A pyproject counts only with a `[tool.ruff]` table; the two ruff files count even when empty.
    """
    for name in FILES:
        data = load(name)
        if data is None:
            continue
        if name != "pyproject.toml":
            return Resolved(name, data)
        tool = as_table(data.get("tool"))
        if "ruff" in tool:
            return Resolved(name, as_table(tool["ruff"]))
    return None


def _hidden_ruff(at: At) -> list[Hider]:
    """What the one config ruff reads excludes. The pyproject's `[tool]` table comes in with `at`, so it is not opened twice."""
    root = at.repo / at.folder

    def load(name: str) -> dict[str, object] | None:
        if name == "pyproject.toml":
            return {"tool": at.tool}
        return read_toml(root / name) if (root / name).is_file() else None

    found = resolve(load)
    ruff = found.settings if found else {}
    lint, fmt = as_table(ruff.get("lint")), as_table(ruff.get("format"))
    out = [Hider("ruff exclude", join(norm(g), at.folder)) for g in (*strings(ruff.get("exclude")), *strings(ruff.get("extend-exclude")))]
    out += [Hider("ruff lint exclude", join(norm(g), at.folder)) for g in strings(lint.get("exclude"))]
    out += [Hider("ruff format exclude", join(norm(g), at.folder)) for g in strings(fmt.get("exclude"))]
    for source in (ruff.get("per-file-ignores"), lint.get("per-file-ignores"), lint.get("extend-per-file-ignores")):
        every = [g for g, rules in as_table(source).items() if "ALL" in strings(rules)]
        out += [Hider("ruff per-file-ignores ALL", join(norm(g), at.folder)) for g in every]
    return out


TOOL = Tool(id="ruff", language="python", header=r"ruff:[[:space:]]*noqa[[:space:]]*$", hidden=_hidden_ruff)
