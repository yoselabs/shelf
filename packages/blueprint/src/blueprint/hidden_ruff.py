"""What ruff keeps out of lint and format: its exclude lists, `per-file-ignores` of `ALL`, and a bare `# ruff: noqa` header."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.hidden_common import Hider, as_table, join, norm, read_toml, strings

if TYPE_CHECKING:
    from pathlib import Path

HEADER = r"ruff:[[:space:]]*noqa[[:space:]]*$"


def hiders(repo: Path, folder: str, tool: dict[str, object]) -> list[Hider]:
    """`tool` is the `[tool]` table of the folder's pyproject; ruff's own files and `[tool.ruff]` are merged, the pyproject last."""
    root = repo / folder
    ruff = {**as_table(read_toml(root / "ruff.toml")), **as_table(read_toml(root / ".ruff.toml")), **as_table(tool.get("ruff"))}
    lint, fmt = as_table(ruff.get("lint")), as_table(ruff.get("format"))
    out = [Hider("ruff exclude", join(norm(g), folder)) for g in (*strings(ruff.get("exclude")), *strings(ruff.get("extend-exclude")))]
    out += [Hider("ruff lint exclude", join(norm(g), folder)) for g in strings(lint.get("exclude"))]
    out += [Hider("ruff format exclude", join(norm(g), folder)) for g in strings(fmt.get("exclude"))]
    for source in (ruff.get("per-file-ignores"), lint.get("per-file-ignores"), lint.get("extend-per-file-ignores")):
        every = [g for g, rules in as_table(source).items() if "ALL" in strings(rules)]
        out += [Hider("ruff per-file-ignores ALL", join(norm(g), folder)) for g in every]
    return out
