"""What Biome keeps out: `files.includes` negations, v1 `ignore` lists, files no positive `includes` entry reaches, `biome-ignore-all`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.hidden_common import Hider, as_table, files_under, gap, join, norm, read_jsonc, strings

if TYPE_CHECKING:
    from pathlib import Path

HEADER = r"biome-ignore-all"
_FILES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".jsonc")


def hiders(repo: Path, folder: str) -> list[Hider]:
    root = repo / folder
    biome = read_jsonc(root / "biome.json") or read_jsonc(root / "biome.jsonc")
    files, out = as_table(biome.get("files")), list[Hider]()
    includes = strings(files.get("includes"))
    out += [Hider("biome includes negation", join(norm(g[1:]), folder)) for g in includes if g.startswith("!")]
    for section in (files, as_table(biome.get("linter")), as_table(biome.get("formatter"))):
        out += [Hider("biome ignore", join(norm(g), folder)) for g in strings(section.get("ignore"))]
    if [g for g in includes if not g.startswith("!")]:
        prefix = "" if folder == "." else f"{folder}/"
        listed = [p.removeprefix(prefix) for p in files_under(repo, folder, _FILES)]
        out += [Hider("biome includes does not reach it", g) for g in gap(includes, listed, folder)]
    return out
