from __future__ import annotations

import itertools
import json
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import approvals, versions
from blueprint.concerns.mise import tool_pins
from blueprint.floor import judge as floor_judge
from blueprint.model import Context, toml_table
from blueprint.profile import detect, load_state
from blueprint.tools import biome as biome_tool
from blueprint.tools import floor_biome, floor_tsc
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

MISE_LINE = {
    "bd": '"github:gastownhall/beads" = {{ version = "{version}", bin = "bd" }}',
    floor_tsc.PACKAGE: floor_tsc.MISE_LINE,
    biome_tool.NAME: ('"github:biomejs/biome" = {{ version = "{version}", bin = "biome", version_prefix = "@biomejs/biome@" }}'),
}
_KEYS = {"bd": "github:gastownhall/beads", biome_tool.NAME: "github:biomejs/biome", floor_tsc.PACKAGE: "npm:typescript"}
_EXACT = {biome_tool.NAME: floor_biome.VERSION}
_TIMEOUT = 600


@dataclass(frozen=True)
class Pinned:
    written: tuple[str, ...] = ()
    error: str = ""


def line(tool: str, version: str) -> str:
    return MISE_LINE.get(tool, '{tool} = "{version}"').format(tool=tool, version=version)


def _installed(tool: str, env: Mapping[str, str], repo: Path) -> str | None:
    done = subprocess.run(
        ["mise", "ls", "--installed", "--json", _KEYS.get(tool, tool)],
        cwd=repo,
        env={**env, **mise_tool.NO_AUTO_INSTALL},
        capture_output=True,
        text=True,
        check=False,
        timeout=_TIMEOUT,
    )
    found = [str(row["version"]) for row in json.loads(done.stdout or "[]")] if done.returncode == 0 else []
    return max((v for v in found if versions.is_release(v)), key=_numbers, default=None)


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _config(repo: Path) -> str | None:
    return next((name for name in (f".config/{mise_tool.CONFIG}", mise_tool.CONFIG) if (repo / name).is_file()), None)


def _missing(repo: Path, env: Mapping[str, str]) -> list[str]:
    today = approvals.local_today()
    context = Context(repo=repo, profile=detect(repo, load_state(repo, today)), env=dict(env))
    config = _config(repo)
    held = toml_table(floor_judge.toml_file(repo, config) or {}, "tools") if config else {}
    named = set(itertools.starmap(tool_pins.tool_name, held.items()))
    return [tool for tool in tool_pins.needed(context) if tool not in named and _KEYS.get(tool, tool) not in held]


def _added(text: str, lines: list[str]) -> str:
    block = "".join(f"{one}\n" for one in lines)
    found = re.search(r"(?m)^\[tools\][ \t]*(?:#.*)?\n", text)
    return f"{text[: found.end()]}{block}{text[found.end() :]}" if found else f"{text.rstrip()}\n\n[tools]\n{block}"


def _moved_biome(repo: Path) -> list[str]:
    written = []
    for name in floor_judge.paths(repo):
        base = name.rsplit("/", 1)[-1]
        if name in floor_biome.PINS:
            old = list(floor_biome.pins(toml_table(floor_judge.toml_file(repo, name) or {}, "tools")))
        elif base == floor_biome.PACKAGES and floor_biome.INSTALLED not in name.split("/"):
            old = list(floor_biome.dependencies(json.loads((repo / name).read_text(encoding="utf-8"))))
        else:
            continue
        if not old or all(found == floor_biome.VERSION for found in old):
            continue
        text = (repo / name).read_text(encoding="utf-8")
        for found in old:
            text = re.sub(
                rf'((?:biome(?:js/biome)?"|{biome_tool.NAME})[^\n]*?"){re.escape(found)}(")',
                rf"\g<1>{floor_biome.VERSION}\g<2>",
                text,
            )
        (repo / name).write_text(text, encoding="utf-8")
        written.append(name)
    return written


def _relock(repo: Path, env: Mapping[str, str], argv: list[str]) -> str:
    done = subprocess.run(argv, cwd=repo, env=dict(env), capture_output=True, text=True, check=False, timeout=_TIMEOUT)
    return "" if done.returncode == 0 else f"`{' '.join(argv)}` failed: {(done.stderr or done.stdout).strip()[-500:]}"


def write(repo: Path, env: Mapping[str, str]) -> Pinned:
    written = _moved_biome(repo)
    for name in [n for n in written if n.endswith(floor_biome.PACKAGES)]:
        folder = repo / name.rpartition("/")[0]
        if error := _relock(folder, env, ["pnpm", "install", "--lockfile-only"]):
            return Pinned(tuple(written), error)
    config = _config(repo)
    if config is None:
        return Pinned(tuple(written))
    wanted = _missing(repo, env)
    lines, unknown = [], []
    for tool in wanted:
        if version := _EXACT.get(tool) or _installed(tool, env, repo):
            lines.append(line(tool, version))
        else:
            unknown.append(tool)
    if unknown:
        return Pinned(tuple(written), f"{config}: pin {', '.join(unknown)} by hand: mise has no installed version to take")
    if lines:
        (repo / config).write_text(_added((repo / config).read_text(encoding="utf-8"), lines), encoding="utf-8")
        written.append(config)
    if lines or config in written:
        keys = [_KEYS.get(tool, tool) for tool in wanted] + (["github:biomejs/biome"] if config in written else [])
        if error := _relock(repo, env, ["mise", "lock", *dict.fromkeys(keys)]):
            return Pinned(tuple(written), error)
    return Pinned(tuple(written))
