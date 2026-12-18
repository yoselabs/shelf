"""TypeScript: what tsconfig keeps out of the type gate (`exclude`, `.ts`/`.tsx` files no `include` entry reaches, `// @ts-nocheck`)."""

from __future__ import annotations

from blueprint.config_at import files_under, gap, join, norm, read_jsonc, strings
from blueprint.tools.base import At, Hider, Tool

TSCONFIG = "tsconfig.json"
BASE = "tsconfig.base.json"
_TS_SUFFIXES = (".ts", ".tsx")


def _hidden_typescript(at: At) -> list[Hider]:
    tsconfig = read_jsonc(at.repo / at.folder / TSCONFIG)
    out = [Hider("tsconfig exclude", join(norm(g), at.folder)) for g in strings(tsconfig.get("exclude"))]
    if include := strings(tsconfig.get("include")):
        prefix = "" if at.folder == "." else f"{at.folder}/"
        listed = [p.removeprefix(prefix) for p in files_under(at.repo, at.folder, _TS_SUFFIXES)]
        out += [Hider("tsconfig include does not reach it", g) for g in gap(include, listed, at.folder)]
    return out


TOOL = Tool(id="typescript", language="node", header=r"@ts-nocheck", hidden=_hidden_typescript)
