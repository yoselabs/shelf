"""What tsconfig keeps out of the type gate: `exclude`, `.ts`/`.tsx` files no `include` entry reaches, `// @ts-nocheck`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.hidden_common import Hider, files_under, gap, join, norm, read_jsonc, strings

if TYPE_CHECKING:
    from pathlib import Path

HEADER = r"@ts-nocheck"
_FILES = (".ts", ".tsx")


def hiders(repo: Path, folder: str) -> list[Hider]:
    tsconfig = read_jsonc(repo / folder / "tsconfig.json")
    out = [Hider("tsconfig exclude", join(norm(g), folder)) for g in strings(tsconfig.get("exclude"))]
    if include := strings(tsconfig.get("include")):
        prefix = "" if folder == "." else f"{folder}/"
        listed = [p.removeprefix(prefix) for p in files_under(repo, folder, _FILES)]
        out += [Hider("tsconfig include does not reach it", g) for g in gap(include, listed, folder)]
    return out
