"""ruff: what it keeps out of lint and format (its exclude lists, `per-file-ignores` of `ALL`, a bare `# ruff: noqa` header)."""

from __future__ import annotations

from blueprint.config_at import as_table, join, norm, read_toml, strings
from blueprint.tools.base import At, Hider, Tool


def _hidden_ruff(at: At) -> list[Hider]:
    """ruff's own files and `[tool.ruff]` are merged, the pyproject last."""
    root = at.repo / at.folder
    ruff = {**as_table(read_toml(root / "ruff.toml")), **as_table(read_toml(root / ".ruff.toml")), **as_table(at.tool.get("ruff"))}
    lint, fmt = as_table(ruff.get("lint")), as_table(ruff.get("format"))
    out = [Hider("ruff exclude", join(norm(g), at.folder)) for g in (*strings(ruff.get("exclude")), *strings(ruff.get("extend-exclude")))]
    out += [Hider("ruff lint exclude", join(norm(g), at.folder)) for g in strings(lint.get("exclude"))]
    out += [Hider("ruff format exclude", join(norm(g), at.folder)) for g in strings(fmt.get("exclude"))]
    for source in (ruff.get("per-file-ignores"), lint.get("per-file-ignores"), lint.get("extend-per-file-ignores")):
        every = [g for g, rules in as_table(source).items() if "ALL" in strings(rules)]
        out += [Hider("ruff per-file-ignores ALL", join(norm(g), at.folder)) for g in every]
    return out


TOOL = Tool(id="ruff", language="python", header=r"ruff:[[:space:]]*noqa[[:space:]]*$", hidden=_hidden_ruff)
