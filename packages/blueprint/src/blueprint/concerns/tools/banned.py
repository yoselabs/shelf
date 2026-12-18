"""`tools.<family>`: the banned tools of `banned_tools.toml`, one audit row per family (owner decision 2026-11-28).

The table is the data: a tool is a bit of TOML (files, tables, dependency names, `packageManager`, recipe patterns), never code. Each
row says per tool what was found, what replaces it and how to move. A tool that cannot be avoided waits through a waiver (ADR 0018).
Not audit-only: it reads files only, so bare `blueprint` (the audit after a pin bump) and the gate step both run it.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.facts import package_json
from blueprint.model import Context, Finding, FixedBy, check, dockerfiles, failing, passing, toml_table, walk
from blueprint.names import canonical_name
from blueprint.tools import mise as mise_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.model import Profile

TABLE = Path(__file__).with_name("banned_tools.toml")
# `pre-commit-config.yaml` matches the hook config in `.config/` (ADR 0035), `.pre-commit-config.yaml` the root one.
_RECIPE_FILES = (
    "justfile",
    "Justfile",
    "*.just",
    "Makefile",
    "*.mk",
    "*.sh",
    ".pre-commit-config.yaml",
    "pre-commit-config.yaml",
    mise_tool.CONFIG,
    ".mise.toml",
)
_MANAGER = re.compile(r'"packageManager"\s*:\s*"([^"]+)"')
_SHOWN = 6
# A comment, or a line that only prints a hint (`echo "pip install x"`), runs no tool.
_NOT_A_COMMAND = ("#", "echo ", "printf ", "@echo ")


@dataclass(frozen=True)
class Tool:
    """One banned tool: where its evidence is looked for, and the fix."""

    name: str
    fix: str
    files: tuple[str, ...] = ()
    tables: tuple[str, ...] = ()
    deps: tuple[str, ...] = ()
    node_deps: tuple[str, ...] = ()
    manager: str = ""
    patterns: tuple[re.Pattern[str], ...] = ()


@dataclass(frozen=True)
class Family:
    """The tools one required tool replaces, and the stacks that must obey."""

    id: str
    statement: str
    required: str
    stacks: tuple[str, ...]
    tools: tuple[Tool, ...]
    replace_with: tuple[str, ...] = ()  # the command that installs `required` once the banned tools are removed (`blueprint apply`)


def families() -> list[Family]:
    """The families of the data table."""
    raw = tomllib.loads(TABLE.read_text(encoding="utf-8"))
    return [
        Family(
            id=str(fam["id"]),
            statement=str(fam["statement"]),
            required=str(fam["required"]),
            stacks=tuple(fam["stacks"]),
            replace_with=tuple(fam.get("replace-with", ())),
            tools=tuple(
                Tool(
                    name=str(t["name"]),
                    fix=str(t["fix"]),
                    files=tuple(t.get("files", ())),
                    tables=tuple(t.get("tables", ())),
                    deps=tuple(t.get("deps", ())),
                    node_deps=tuple(t.get("node-deps", ())),
                    manager=str(t.get("manager", "")),
                    patterns=tuple(re.compile(p) for p in t.get("patterns", ())),
                )
                for t in fam["tool"]
            ),
        )
        for fam in raw["family"]
    ]


def _rel(ctx: Context, path: Path) -> str:
    return path.relative_to(ctx.repo).as_posix()


def _visible(ctx: Context, paths: Iterable[Path]) -> list[Path]:
    """`paths` minus what git ignores: a client workspace in .gitignore is not part of the repo (2026-12-15: `tools.uv-only` failed on one
    in the main checkout only, and its waiver then read as unused). Outside a git repo, every path stays."""
    listed = ctx.git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is None:
        return list(paths)
    known = {p for p in listed.split("\0") if p}
    return [p for p in paths if _rel(ctx, p) in known]


def _walk(ctx: Context, pattern: str, depth: int) -> list[Path]:
    return _visible(ctx, walk(ctx.repo, pattern, depth, ctx.profile.ignore))


def _named_files(ctx: Context, tool: Tool) -> list[str]:
    """Repo-relative files matching the tool's names; a requirements file beside a `uv.lock` is an export and does not count."""
    found: list[str] = []
    for pattern in tool.files:
        name = pattern.rsplit("/", 1)[-1]
        for path in _walk(ctx, name, 4):
            rel = _rel(ctx, path)
            if not fnmatch(rel, pattern) and "/" in pattern:
                continue
            if name.startswith("requirements") and (path.parent / uv_tool.LOCK).is_file():
                continue
            found.append(rel)
    return sorted(set(found))


def _toml_tables(ctx: Context, tool: Tool) -> list[str]:
    found: list[str] = []
    for spec in tool.tables:
        file, _, dotted = spec.partition(":")
        for path in _walk(ctx, file, 3):
            found.extend(f"[{dotted}] in {_rel(ctx, p)}" for p in [path] if toml_table(ctx.toml(_rel(ctx, p)), *dotted.split(".")))
    return found


def _dependency_specs(data: dict[str, object]) -> list[tuple[tuple[str, ...], str]]:
    """`(uv flags that name the place, canonical name)` for every dependency string in a pyproject: project (no flags),
    optional-dependencies (`--optional extra`), dependency-groups (`--group name`)."""
    found: list[tuple[tuple[str, ...], str]] = []

    def add(flags: tuple[str, ...], specs: object) -> None:
        for spec in specs if isinstance(specs, list) else []:
            named = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", spec.strip()) if isinstance(spec, str) else None
            if named:
                found.append((flags, canonical_name(named.group(0))))

    add((), toml_table(data, "project").get("dependencies"))
    for table, flag in (
        (toml_table(data, "project", "optional-dependencies"), "--optional"),
        (toml_table(data, "dependency-groups"), "--group"),
    ):
        for group, specs in table.items():
            add((flag, group), specs)
    return found


def python_dep_hits(ctx: Context, tool: Tool) -> list[tuple[str, tuple[str, ...], str]]:
    """`(pyproject, uv flags, name)` for each of the tool's `deps` found in a pyproject."""
    wanted = {canonical_name(d) for d in tool.deps}
    found: list[tuple[str, tuple[str, ...], str]] = []
    for path in _walk(ctx, "pyproject.toml", 3):
        found += [(_rel(ctx, path), flags, name) for flags, name in _dependency_specs(ctx.toml(_rel(ctx, path))) if name in wanted]
    return sorted(set(found))


def _deps(ctx: Context, tool: Tool) -> list[str]:
    if not tool.deps:
        return []
    names = {(rel, name) for rel, _, name in python_dep_hits(ctx, tool)}
    return [f"dependency {name} in {rel}" for rel, name in sorted(names)]


def node_dep_hits(ctx: Context, tool: Tool) -> list[tuple[str, str]]:
    """`(package.json, name)` for a dependency or devDependency matching a `node-deps` glob (`@radix-ui/*`)."""
    if not tool.node_deps:
        return []
    found: list[tuple[str, str]] = []
    for path in _walk(ctx, "package.json", 4):
        data = package_json(path)
        tables = (data.get("dependencies"), data.get("devDependencies"))
        names = {n for table in tables if isinstance(table, dict) for n in table}
        found += [(_rel(ctx, path), n) for n in sorted(names) if any(fnmatch(n, g) for g in tool.node_deps)]
    return found


def _node_deps(ctx: Context, tool: Tool) -> list[str]:
    return [f"dependency {n} in {rel}" for rel, n in node_dep_hits(ctx, tool)]


def named_files(ctx: Context, tool: Tool) -> list[str]:
    """The repo-relative files that name `tool` (its config files)."""
    return _named_files(ctx, tool)


def _managers(ctx: Context) -> list[tuple[str, str]]:
    """`(manager name, "<package.json>: packageManager <value>")` for every package.json that names a manager."""
    found: list[tuple[str, str]] = []
    for path in _walk(ctx, "package.json", 4):
        named = _MANAGER.search(ctx.read(_rel(ctx, path)) or "")
        if named:
            value = named.group(1)
            found.append((value.split("@", 1)[0], f"{_rel(ctx, path)}: packageManager {value}"))
    return found


def _recipe_files(ctx: Context) -> list[Path]:
    paths = {p for pattern in _RECIPE_FILES for p in _walk(ctx, pattern, 4)}
    paths |= set(_visible(ctx, dockerfiles(ctx.repo, ctx.profile.ignore)))
    return sorted(paths)


def _recipe_hits(ctx: Context, tool: Tool, paths: list[Path]) -> list[str]:
    found: list[str] = []
    for path in paths:
        text = ctx.read(_rel(ctx, path)) or ""
        for number, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith(_NOT_A_COMMAND):
                continue
            if any(p.search(line) for p in tool.patterns):
                found.append(f"{_rel(ctx, path)}:{number} `{line.strip()[:80]}`")
    return found


def _capped(items: list[str]) -> str:
    return ", ".join(items[:_SHOWN]) + (f", +{len(items) - _SHOWN} more" if len(items) > _SHOWN else "")


def evidence(ctx: Context, family: Family) -> dict[str, list[str]]:
    """Per tool name, what the repo shows of it. A `packageManager` naming no listed tool counts under its own name."""
    paths = _recipe_files(ctx)
    found = {
        t.name: [
            *_named_files(ctx, t),
            *_toml_tables(ctx, t),
            *_deps(ctx, t),
            *_node_deps(ctx, t),
            *_recipe_hits(ctx, t, paths),
        ]
        for t in family.tools
    }
    if any(t.manager for t in family.tools):
        for manager, where in _managers(ctx):
            if manager == family.required:
                continue
            owner = next((t.name for t in family.tools if t.manager == manager), manager)
            found.setdefault(owner, []).append(where)
    return {name: items for name, items in found.items() if items}


def judge(ctx: Context, family: Family) -> Finding:
    """Passing when no banned tool shows; else failing, each tool named with its evidence and the way to `family.required`."""
    found = evidence(ctx, family)
    if not found:
        banned = ", ".join(t.name for t in family.tools)
        return passing(f"no {banned} file, table, dependency or recipe line; {family.required} only")
    fixes = {t.name: t.fix for t in family.tools}
    say = [f"you use {name} ({_capped(items)}): use {family.required}" for name, items in found.items()]
    how = [f"{name}: {fixes.get(name, f'replace it with {family.required}')}" for name in found]
    return failing(
        "; ".join(say),
        f"use {family.required}, not {' or '.join(found)}. "
        + " | ".join(how)
        + ". A tool that truly cannot be avoided waits through a waiver ([[tool.blueprint.waivers]], ADR 0018).",
        FixedBy.OWNER,
    )


def _register(family: Family) -> None:
    def applies(profile: Profile) -> bool:
        return "*" in family.stacks or any(s in family.stacks for s in profile.stacks)

    applies.__doc__ = "any repo" if "*" in family.stacks else f"the repo has a {' or '.join(family.stacks)} stack"

    def run(ctx: Context) -> Finding:
        return judge(ctx, family)

    run.__doc__ = family.statement
    check(f"tools.{family.id}", family.statement, applies=applies)(run)


for _family in families():
    _register(_family)
