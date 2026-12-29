from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from blueprint.config_table import Table


@dataclass(frozen=True)
class MarkerEntry:
    name: str
    values: tuple[str, ...]
    names: bool


def read(state: Table) -> tuple[MarkerEntry, ...]:
    return tuple(MarkerEntry(m.text("name"), m.texts("values"), m.flag("names")) for m in state.tables("marker"))
