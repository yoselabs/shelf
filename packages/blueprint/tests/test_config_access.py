"""`blueprint.config` is the one reader of blueprint's config, and its schema holds no key nobody reads (shelf-m9xf.3, .5).

A module reading `[tool.blueprint]` or a state file raw fails here with the way to read it; so does a config field no module
reads (delete it, and the audit names the key unknown). The field check is by attribute name, so it is a floor.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
from pathlib import Path

from blueprint import config

_SRC = Path(config.__file__).parent
_HINT = "read blueprint's config through `blueprint.config` (config.tool(repo), config.state(repo)), never raw TOML"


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


def test_no_module_reads_blueprints_config_raw() -> None:
    found = sorted(_offenders())
    assert not found, f"{found}: {_HINT}"


def test_every_config_field_has_a_reader() -> None:
    read = {n.attr for tree in _modules().values() for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    tables = [c for _, c in inspect.getmembers(config, inspect.isclass) if dataclasses.is_dataclass(c) and c.__module__ == config.__name__]
    dead = sorted(f"{c.__name__}.{f.name}" for c in tables for f in dataclasses.fields(c) if f.name not in read)
    assert not dead, f"{dead}: no module reads it; delete the field (blueprint then names the key unknown) or read it"


def test_a_planted_raw_read_is_found() -> None:
    assert _reads_raw(ast.parse('toml_table(data, "tool", "blueprint")'))
    assert _reads_raw(ast.parse('data["tool"].get("blueprint")'))
    assert _reads_raw(ast.parse('data["tool"]["blueprint"]'))
    assert not _reads_raw(ast.parse('metadata.version("blueprint")'))
