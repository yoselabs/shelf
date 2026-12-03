"""`blueprint.config` is the one reader of blueprint's config, and its schema holds no key nobody reads (shelf-m9xf.3).

Two lists below only shrink: a module still reading the config raw, and a field no module reads yet. Moving a reader onto
`blueprint.config` deletes its row; a field that gains a reader deletes its row. A new entry in either is a design mistake.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
from pathlib import Path

from blueprint import config

_SRC = Path(config.__file__).parent
_HINT = "read blueprint's config through `blueprint.config` (config.tool(repo), config.state(repo)), never raw TOML"

# Modules that still read `[tool.blueprint]` or the state file raw: each move onto `blueprint.config` deletes its row.
_RAW_READERS = {
    "gate_units.py": "[tool.blueprint.test], read with a git Reader for the merge-base (shelf-m9xf.5)",
    "waivers.py": "[[tool.blueprint.waivers]] from both files (shelf-m9xf.5)",
    "profile.py": "load_state: profile, override, edge, plugins, settings; verifiable.py reads [tool.blueprint.verify] (shelf-m9xf.5)",
}
# Fields whose name no module reads as an attribute yet: their readers are still raw. By name, so it is a floor: a field
# named like another object's attribute (`id`, `reason`) passes here and is held only by the raw-reader list.
_UNREAD = {
    "EdgeEntry": {"source", "target", "via"},
    "ProfileConfig": {"packages"},
    "SettingsConfig": {"worktree_sync_hours", "clean_clone_seconds"},
    "ToolConfig": {"verify"},
    "VerifyConfig": {"pure_core", "platforms"},
    "WaiverEntry": {"since"},
}


def _modules() -> dict[str, ast.Module]:
    return {
        p.relative_to(_SRC).as_posix(): ast.parse(p.read_text(encoding="utf-8"))
        for p in sorted(_SRC.rglob("*.py"))
        if p.name != "config.py" or p.parent != _SRC
    }


def _reads_raw(tree: ast.Module) -> bool:
    """A `"blueprint"` key taken from parsed TOML, or the state-file names used to open it."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "STATE_FILES":
            return True
        if isinstance(node, ast.Call) and any(isinstance(a, ast.Constant) and a.value == "blueprint" for a in node.args):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr == "get") or (isinstance(func, ast.Name) and func.id == "toml_table"):
                return True
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and node.slice.value == "blueprint":
            return True
    return False


def _offenders() -> set[str]:
    return {name for name, tree in _modules().items() if _reads_raw(tree)}


def test_only_the_listed_modules_read_blueprints_config_raw() -> None:
    found = _offenders()
    new = sorted(found - set(_RAW_READERS))
    assert not new, f"{new}: {_HINT}"
    assert not sorted(set(_RAW_READERS) - found), "no longer reads raw: delete its row"


def test_every_config_field_has_a_reader_or_a_row() -> None:
    read = {n.attr for tree in _modules().values() for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    tables = [c for _, c in inspect.getmembers(config, inspect.isclass) if dataclasses.is_dataclass(c) and c.__module__ == config.__name__]
    dead = sorted(
        f"{c.__name__}.{f.name}"
        for c in tables
        for f in dataclasses.fields(c)
        if f.name not in read and f.name not in _UNREAD.get(c.__name__, set())
    )
    assert not dead, f"{dead}: no module reads it; delete the field (blueprint then names the key unknown) or read it"
    stale = sorted(f"{c}.{f}" for c, fields in _UNREAD.items() for f in fields if f in read)
    assert not stale, f"{stale}: has a reader now; delete it from _UNREAD"


def test_a_planted_raw_read_is_found() -> None:
    assert _reads_raw(ast.parse('toml_table(data, "tool", "blueprint")'))
    assert _reads_raw(ast.parse('data["tool"].get("blueprint")'))
    assert _reads_raw(ast.parse('data["tool"]["blueprint"]'))
    assert not _reads_raw(ast.parse('metadata.version("blueprint")'))
