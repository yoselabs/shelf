from __future__ import annotations

import posixpath
import subprocess
from typing import TYPE_CHECKING

from blueprint.config_at import as_table, files_under, gap, join, norm, read_jsonc, strings
from blueprint.tools.base import At, Hider, Tool

if TYPE_CHECKING:
    from pathlib import Path

NAME = "biome"
JSON = "biome.json"
JSONC = "biome.jsonc"
FILES = (JSON, JSONC)
CI = "biome ci --error-on-warnings"
WRITE = "biome check --write"
FORMAT = "biome format --write"
SETUP = "pnpm install --frozen-lockfile"
_BIOME_SUFFIXES = (".ts", ".tsx", ".cts", ".mts", ".js", ".jsx", ".mjs", ".cjs", ".json", ".jsonc", ".css")


def ignored_tracked(repo: Path, config: str) -> bool:
    done = subprocess.run(["git", "ls-files", "-ci", "--exclude-standard", "-z"], cwd=repo, capture_output=True, check=False, timeout=120)
    if done.returncode:
        message = "git cannot list ignored tracked files for Biome"
        raise ValueError(message)
    folder = posixpath.dirname(config)
    prefix = folder + "/" if folder else ""
    return any(name.startswith(prefix) and name.endswith(_BIOME_SUFFIXES) for name in done.stdout.decode().split("\0") if name)


def _hidden_biome(at: At) -> list[Hider]:
    configs = files_under(at.repo, at.folder, FILES)
    folders = {posixpath.dirname(path) or "." for path in configs if "node_modules" not in path.split("/")}
    return [hider for folder in sorted(folders) for hider in _hidden_config(At(at.repo, folder, {}))]


def _hidden_config(at: At) -> list[Hider]:
    root = at.repo / at.folder
    biome = read_jsonc(root / (JSON if (root / JSON).is_file() else JSONC))
    files, out = as_table(biome.get("files")), list[Hider]()
    includes = strings(files.get("includes"))
    out += [Hider("biome includes negation", join(norm(g.lstrip("!")), at.folder)) for g in includes if g.startswith("!")]
    for section in (files, as_table(biome.get("linter")), as_table(biome.get("formatter"))):
        out += [Hider("biome ignore", join(norm(g), at.folder)) for g in strings(section.get("ignore"))]
    if [g for g in includes if not g.startswith("!")]:
        prefix = "" if at.folder == "." else f"{at.folder}/"
        listed = [p.removeprefix(prefix) for p in files_under(at.repo, at.folder, _BIOME_SUFFIXES)]
        out += [Hider("biome includes does not reach it", g) for g in gap(includes, listed, at.folder)]
    return out


TOOL = Tool(id="biome", language="node", header=r"biome-ignore-all", hidden=_hidden_biome)
