from __future__ import annotations

import itertools
import json
import re
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

import stream_proc

from blueprint import approvals, code_files, versions
from blueprint.concerns.mise import tool_pins
from blueprint.floor import judge as floor_judge
from blueprint.model import Context, toml_table
from blueprint.profile import detect, load_state
from blueprint.stacks.node.tools import biome as biome_tool
from blueprint.stacks.node.tools import floor_biome, floor_tsc, node_commands
from blueprint.tools import mise as mise_tool

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

MISE_LINE = {
    "bd": '"github:gastownhall/beads" = {{ version = "{version}", bin = "bd" }}',
    floor_tsc.PACKAGE: floor_tsc.MISE_LINE,
    biome_tool.NAME: floor_biome.MISE_LINE,
}
_KEYS = {"bd": "github:gastownhall/beads", biome_tool.NAME: floor_biome.MISE_KEY, floor_tsc.PACKAGE: floor_tsc.MISE_KEY}
_EXACT = {biome_tool.NAME: floor_biome.VERSION, "conftest": "0.71.1"}
_TIMEOUT = 600


@dataclass(frozen=True)
class Pinned:
    written: tuple[str, ...] = ()
    error: str = ""


def line(tool: str, version: str) -> str:
    return MISE_LINE.get(tool, '{tool} = "{version}"').format(tool=tool, version=version)


def _installed_release(tool: str, env: Mapping[str, str], repo: Path) -> str | None:
    done = stream_proc.completed_text(
        ["mise", "ls", "--installed", "--json", _KEYS.get(tool, tool)],
        cwd=repo,
        env={**env, **mise_tool.NO_AUTO_INSTALL},
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    found = [str(row["version"]) for row in json.loads(done.stdout or "[]")] if done.returncode == 0 else []
    return max((v for v in found if versions.is_release(v)), key=_release_order, default=None)


def _release_order(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _mise_config(repo: Path) -> str | None:
    return next((name for name in (f".config/{mise_tool.CONFIG}", mise_tool.CONFIG) if (repo / name).is_file()), None)


def _unnamed_tools(repo: Path, env: Mapping[str, str]) -> list[str]:
    today = approvals.local_today()
    context = Context(repo=repo, profile=detect(repo, load_state(repo, today)), env=dict(env))
    config = _mise_config(repo)
    held = toml_table(floor_judge.toml_file(repo, config) or {}, "tools") if config else {}
    named = set(itertools.starmap(tool_pins.tool_name, held.items()))
    return [tool for tool in tool_pins.needed(context) if tool not in named and _KEYS.get(tool, tool) not in held]


def _added(text: str, lines: list[str]) -> str:
    block = "".join(f"{one}\n" for one in lines)
    found = re.search(r"(?m)^\[tools\][ \t]*(?:#.*)?\n", text)
    return f"{text[: found.end()]}{block}{text[found.end() :]}" if found else f"{text.rstrip()}\n\n[tools]\n{block}"


def _moved_biome(repo: Path) -> list[str]:
    written = []
    for name in code_files.authored(floor_judge.paths(repo), repo):
        base = name.rsplit("/", 1)[-1]
        if name in floor_biome.PINS:
            old = list(floor_biome.pins(toml_table(floor_judge.toml_file(repo, name) or {}, "tools")))
        elif base == floor_biome.PACKAGES and floor_biome.INSTALLED not in name.split("/"):
            old = list(floor_biome.dependencies(json.loads((repo / name).read_text(encoding="utf-8"))))
        else:
            continue
        accepts = floor_biome.accepts if base == floor_biome.PACKAGES else floor_biome.pinned
        if not old or all(accepts(found) for found in old):
            continue
        text = (repo / name).read_text(encoding="utf-8")
        for found in old:
            if not accepts(found):
                text = floor_biome.repinned(text, found)
        (repo / name).write_text(text, encoding="utf-8")
        written.append(name)
    return written


def _relock(repo: Path, env: Mapping[str, str], argv: list[str]) -> str:
    done = stream_proc.completed_text(argv, cwd=repo, env=dict(env), capture_output=True, check=False, timeout=_TIMEOUT)
    return "" if done.returncode == 0 else f"`{' '.join(argv)}` failed: {(done.stderr or done.stdout).strip()[-500:]}"


def write(repo: Path, env: Mapping[str, str]) -> Pinned:
    written = _moved_biome(repo)
    for name in [n for n in written if n.endswith(floor_biome.PACKAGES)]:
        folder = repo / name.rpartition("/")[0]
        if error := _relock(folder, env, [*node_commands.LOCK_ONLY]):
            return Pinned(tuple(written), error)
    config = _mise_config(repo)
    if config is None:
        return Pinned(tuple(written))
    wanted = _unnamed_tools(repo, env)
    lines: list[str] = []
    unknown: list[str] = []
    for tool in wanted:
        if version := _EXACT.get(tool) or _installed_release(tool, env, repo):
            lines.append(line(tool, version))
        else:
            unknown.append(tool)
    if unknown:
        return Pinned(tuple(written), f"{config}: pin {', '.join(unknown)} by hand: mise has no installed version to take")
    if lines:
        (repo / config).write_text(_added((repo / config).read_text(encoding="utf-8"), lines), encoding="utf-8")
        written.append(config)
    if lines or config in written:
        keys = [_KEYS.get(tool, tool) for tool in wanted] + ([floor_biome.MISE_KEY] if config in written else [])
        if error := _relock(repo, env, ["mise", "lock", *dict.fromkeys(keys)]):
            return Pinned(tuple(written), error)
    return Pinned(tuple(written))


def compose_plan(repo: Path) -> str:
    config = _mise_config(repo)
    if config is None or "compose" not in detect(repo, load_state(repo)).stacks:
        return ""
    held = toml_table(floor_judge.toml_file(repo, config) or {}, "tools")
    if any(tool_pins.tool_name(key, spec) == "conftest" for key, spec in held.items()):
        return ""
    return "pin conftest 0.71.1 and lock it, preserving existing mise lock files"


def write_workflows(repo: Path, env: Mapping[str, str]) -> Pinned:
    config = _mise_config(repo) or ".config/mise.toml"
    target = repo / config
    before = target.read_text(encoding="utf-8") if target.exists() else ""
    tools = toml_table(floor_judge.toml_file(repo, config) or {}, "tools")
    if any(tool_pins.tool_name(key, spec) == "actionlint" for key, spec in tools.items()):
        return Pinned()
    if target.is_symlink() or not target.resolve().is_relative_to(repo.resolve()):
        return Pinned(error=f"{config}: tool pins must stay inside the repository")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_added(before, [line("actionlint", "1.7.12")]), encoding="utf-8")
    main_lock = repo / config.replace(".toml", ".lock")
    locks = [main_lock, *sorted((repo / ".config/mise/locks").rglob("*"))]
    held = {p: p.read_bytes() for p in locks if p.is_file()}
    try:
        error = _relock(repo, env, ["mise", "lock", "actionlint"])
    except (OSError, subprocess.SubprocessError) as exc:
        error = f"mise lock actionlint failed: {exc}"
    for path, data in held.items():
        if error or path != repo / config.replace(".toml", ".lock"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    if error:
        if main_lock not in held:
            try:
                main_lock.unlink()
            except FileNotFoundError:
                error += "; no new lock file to remove"
        if before:
            target.write_text(before, encoding="utf-8")
        else:
            target.unlink()
        return Pinned(error=error)
    return Pinned((config, config.replace(".toml", ".lock")))


def write_compose(
    repo: Path,
    env: Mapping[str, str],
    lock: Callable[[Path, Mapping[str, str], list[str]], str] = _relock,
) -> Pinned:
    if not compose_plan(repo) or (config := _mise_config(repo)) is None:
        return Pinned()
    target = repo / config
    target.write_text(_added(target.read_text(encoding="utf-8"), [line("conftest", "0.71.1")]), encoding="utf-8")
    locks = repo / ".config/mise/locks"
    held = {p: p.read_bytes() for p in sorted(locks.rglob("*")) if p.is_file()}
    try:
        error = lock(repo, env, ["mise", "lock", "conftest"])
    finally:
        for path, data in held.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    return Pinned((config,), error)
