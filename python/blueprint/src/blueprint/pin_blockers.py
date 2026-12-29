from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from blueprint.migration import Entry

_DERIVED = "; blocked by "
_SOURCE = "tool.uv.sources."
_NEEDS = "needs your decision: migrate to the replacement, drop the dependency or waive it"
_STEP = "; step: "
_NEEDS_STEP = "needs the step it names, then a rerun of bare `blueprint`"


def _is_root(entry: Entry) -> bool:
    return entry.status == "blocked" and _DERIVED not in entry.reason


def _held_name(entry: Entry) -> str:
    return entry.selector.removeprefix(_SOURCE).removesuffix(".tag") if entry.selector.startswith(_SOURCE) else entry.selector


def message(entries: Iterable[Entry]) -> str:
    entries = list(entries)
    blocked = [entry for entry in entries if entry.status == "blocked"]
    roots = [entry for entry in blocked if _is_root(entry)] or blocked[:1]
    if not roots:
        return ""
    decisions = "; ".join(f"blocked decision {entry.id}: {entry.reason}" for entry in roots)
    held = sorted({_held_name(entry) for entry in entries if entry.kind == "dependency" and entry.status != "informational"})
    waiting = f"; the pin move of {', '.join(held)} could go ahead without it but waits" if held else ""
    needs = _NEEDS_STEP if all(_STEP in entry.reason for entry in roots) else _NEEDS
    return f"{decisions}; {needs}{waiting}; no shelf pin moves, and apply writes nothing, until it is resolved"
