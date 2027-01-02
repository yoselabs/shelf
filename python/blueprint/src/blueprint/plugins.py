from __future__ import annotations

import functools
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from blueprint.toml_shape import STR, Array, Table, check

PLUGIN_DIR = Path(__file__).resolve().parent / "plugins"
STACKS_DIR = PLUGIN_DIR.parent / "stacks"
DEFAULTS = ("detected", "on", "off")

PLUGIN = Table(
    {
        "id": STR,
        "title": STR,
        "default": STR,
        "requires": Array(STR),
        "rows": Array(STR),
        "modules": Array(STR),
        "snippet": Array(Table({"name": STR, "stack": STR, "frameworks": Array(STR)})),
    }
)


@dataclass(frozen=True)
class Snippet:
    name: str
    stack: str
    frameworks: tuple[str, ...] = ()
    plugin: str = ""


@dataclass(frozen=True)
class Plugin:
    id: str
    title: str
    default: str
    requires: tuple[str, ...]
    rows: tuple[str, ...]
    modules: tuple[str, ...] = ()
    snippets: tuple[Snippet, ...] = ()

    def owns(self, row_id: str) -> bool:
        return any(fnmatchcase(row_id, pattern) for pattern in self.rows)


def load_plugins(directory: Path = PLUGIN_DIR, stacks: Path = STACKS_DIR) -> dict[str, Plugin]:
    return dict(_shipped()) if directory == PLUGIN_DIR and stacks == STACKS_DIR else _parse(directory, stacks)


@functools.cache
def _shipped() -> dict[str, Plugin]:
    return _parse(PLUGIN_DIR, STACKS_DIR)


def _parse(directory: Path, stacks: Path) -> dict[str, Plugin]:
    found: dict[str, Plugin] = {}
    files = sorted(directory.glob("*.toml"))
    if directory == PLUGIN_DIR or stacks != STACKS_DIR:
        files.extend(sorted(stacks.glob("*/plugin.toml")))
    for path in sorted(files):
        data = check(PLUGIN, tomllib.loads(path.read_text()), path.name)
        plugin = Plugin(
            id=str(data["id"]),
            title=str(data["title"]),
            default=str(data["default"]),
            requires=tuple(data.get("requires", ())),
            rows=tuple(data["rows"]),
            modules=tuple(data.get("modules", ())),
            snippets=tuple(
                Snippet(str(raw["name"]), str(raw["stack"]), tuple(raw.get("frameworks", ())), str(data["id"]))
                for raw in data.get("snippet", ())
            ),
        )
        found[plugin.id] = plugin
    return found


def owners_of(row_id: str, plugins: dict[str, Plugin]) -> list[str]:
    return [p.id for p in plugins.values() if p.owns(row_id)]


def plugin_of(row_id: str, plugins: dict[str, Plugin] | None = None) -> str:
    owners = owners_of(row_id, plugins if plugins is not None else load_plugins())
    return owners[0] if len(owners) == 1 else "?"


def resolve(switches: tuple[tuple[str, bool], ...], plugins: dict[str, Plugin] | None = None) -> dict[str, str]:
    plugins = plugins if plugins is not None else load_plugins()
    chosen = dict(switches)
    reasons: dict[str, str] = {}
    for plugin in plugins.values():
        if chosen.get(plugin.id) is False:
            reasons[plugin.id] = "switched off in .config/blueprint.toml"
        elif plugin.default == "off" and chosen.get(plugin.id) is not True:
            reasons[plugin.id] = "off by default; switch it on in .config/blueprint.toml"
    changed = True
    while changed:
        changed = False
        for plugin in plugins.values():
            if plugin.id in reasons:
                continue
            blocked = next((dep for dep in plugin.requires if dep in reasons), None)
            if blocked is not None:
                reasons[plugin.id] = f"requires {blocked}, which is not asked ({reasons[blocked]})"
                changed = True
    return reasons


def notices_for(reasons: dict[str, str], plugins: dict[str, Plugin] | None = None) -> tuple[str, ...]:
    plugins = plugins if plugins is not None else load_plugins()
    return tuple(f"plugin `{pid}` is not asked: {why}" for pid, why in reasons.items() if pid in plugins)


def requires_closure(plugin_id: str, plugins: dict[str, Plugin]) -> set[str]:
    seen: set[str] = set()
    stack = list(plugins[plugin_id].requires)
    while stack:
        dep = stack.pop()
        if dep not in seen:
            seen.add(dep)
            stack.extend(plugins[dep].requires)
    return seen
