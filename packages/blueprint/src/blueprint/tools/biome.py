"""Biome: what it keeps out (`includes` negations, v1 `ignore` lists, files no positive `includes` reaches, `biome-ignore-all`)."""

from __future__ import annotations

from blueprint.config_at import as_table, files_under, gap, join, norm, read_jsonc, strings
from blueprint.tools.base import At, Hider, Tool

NAME = "biome"  # the program
JSON = "biome.json"
JSONC = "biome.jsonc"
FILES = (JSON, JSONC)
CI = "biome ci --error-on-warnings"  # what the gate's `lint` step runs (via the package runner), warnings failing too
WRITE = "biome check --write"  # the safe autofix: formats and applies the fixes biome calls safe, never the unsafe ones
FORMAT = "biome format --write"  # the repo's own Biome settles the layout of a file blueprint wrote: the layout is never guessed
SETUP = "pnpm install --frozen-lockfile"  # the packages the tool needs; apply never runs it
_BIOME_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", ".jsonc")


def _hidden_biome(at: At) -> list[Hider]:
    root = at.repo / at.folder
    biome = read_jsonc(root / JSON) or read_jsonc(root / JSONC)
    files, out = as_table(biome.get("files")), list[Hider]()
    includes = strings(files.get("includes"))
    out += [Hider("biome includes negation", join(norm(g[1:]), at.folder)) for g in includes if g.startswith("!")]
    for section in (files, as_table(biome.get("linter")), as_table(biome.get("formatter"))):
        out += [Hider("biome ignore", join(norm(g), at.folder)) for g in strings(section.get("ignore"))]
    if [g for g in includes if not g.startswith("!")]:
        prefix = "" if at.folder == "." else f"{at.folder}/"
        listed = [p.removeprefix(prefix) for p in files_under(at.repo, at.folder, _BIOME_SUFFIXES)]
        out += [Hider("biome includes does not reach it", g) for g in gap(includes, listed, at.folder)]
    return out


TOOL = Tool(id="biome", language="node", header=r"biome-ignore-all", hidden=_hidden_biome)
