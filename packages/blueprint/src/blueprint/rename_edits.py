"""The three edits a renamed shelf package needs in a manifest, and what makes each one the map's own (shelf-nbmm.196).

`shelf_sources.toml` `[renamed]` derives every byte of them, so a proposal is approvable exactly when it is that derivation:

| edit | selector | before -> after |
|---|---|---|
| source key | `tool.uv.sources.<old>` | `<old>` -> `<new>` |
| dependency string | `project.dependencies[3]` (any requirement array) | `<old>[extra]>=1` -> `<new>[extra]>=1`: the name alone |
| source subdirectory | `tool.uv.sources.<old>.subdirectory` | `packages/<old>` -> `packages/<new>` |

Anything else (another name, another folder, another byte of a requirement) is not the map's and stays refused.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import shelf_sources
from blueprint.names import canonical_name

if TYPE_CHECKING:
    from blueprint.migration import Entry

_SOURCES = "tool.uv.sources."
_NAME = re.compile(r"^(\s*)([A-Za-z0-9][A-Za-z0-9._-]*)")
_INDEXED = re.compile(r"\[\d+\](\.requirement)?$")


def _new_name(old: str) -> str | None:
    return {canonical_name(name): new for name, new in shelf_sources.renamed().items()}.get(canonical_name(old))


def kind(entry: Entry) -> str | None:
    """`key`, `requirement` or `subdirectory` when `entry` is exactly that rename edit of the map; None otherwise."""
    if entry.kind != "dependency" or entry.before is None or entry.after is None:
        return None
    selector = entry.selector
    if selector.startswith(_SOURCES) and "." not in selector.removeprefix(_SOURCES):
        return "key" if entry.before == selector.removeprefix(_SOURCES) and entry.after == _new_name(entry.before) else None
    if selector.startswith(_SOURCES) and selector.endswith(".subdirectory"):
        old = selector.removeprefix(_SOURCES).removesuffix(".subdirectory")
        return "subdirectory" if _new_name(old) is not None and entry.after == f"packages/{_new_name(old)}" else None
    if _INDEXED.search(selector) and (match := _NAME.match(entry.before)) is not None:
        new = _new_name(match.group(2))
        moved = None if new is None else entry.before[: match.start(2)] + new + entry.before[match.end(2) :]
        return "requirement" if moved == entry.after else None
    return None


def old_package(entry: Entry) -> str | None:
    """The canonical name of the package a rename edit moves off, or None when `entry` is not one."""
    found = kind(entry)
    if found is None:
        return None
    if found == "requirement":
        match = _NAME.match(entry.before or "")
        return canonical_name(match.group(2)) if match else None
    old = entry.selector.removeprefix(_SOURCES).removesuffix(".subdirectory")
    return canonical_name(old)
