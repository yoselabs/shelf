from __future__ import annotations

import re
from typing import TYPE_CHECKING

from blueprint import shelf_snapshot, shelf_sources
from blueprint.names import canonical_name

if TYPE_CHECKING:
    from blueprint.migration import Entry

_SOURCES = "tool.uv.sources."
_NAME = re.compile(r"^(\s*)([A-Za-z0-9][A-Za-z0-9._-]*)")
_INDEXED = re.compile(r"\[\d+\](\.requirement)?$")


def _new_name(old: str) -> str | None:
    return {canonical_name(name): new for name, new in shelf_sources.renamed().items()}.get(canonical_name(old))


def kind(entry: Entry) -> str | None:
    if entry.kind != "dependency" or entry.before is None or entry.after is None:
        return None
    selector = entry.selector
    if selector.startswith(_SOURCES) and "." not in selector.removeprefix(_SOURCES):
        return "key" if entry.before == selector.removeprefix(_SOURCES) and entry.after == _new_name(entry.before) else None
    if selector.startswith(_SOURCES) and selector.endswith(".subdirectory"):
        old = selector.removeprefix(_SOURCES).removesuffix(".subdirectory")
        name = _new_name(old)
        return "subdirectory" if name is not None and entry.after == shelf_snapshot.subdirectory(name) else None
    if _INDEXED.search(selector) and (match := _NAME.match(entry.before)) is not None:
        new = _new_name(match.group(2))
        moved = None if new is None else entry.before[: match.start(2)] + new + entry.before[match.end(2) :]
        return "requirement" if moved == entry.after else None
    return None


def old_package(entry: Entry) -> str | None:
    found = kind(entry)
    if found is None:
        return None
    if found == "requirement":
        match = _NAME.match(entry.before or "")
        return canonical_name(match.group(2)) if match else None
    old = entry.selector.removeprefix(_SOURCES).removesuffix(".subdirectory")
    return canonical_name(old)
