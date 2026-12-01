"""The two facts every detector reads: the modules of the code base and the import statements between them."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Import:
    """One import statement: `importer` imports `imported` at `line` of its file (static: lazy and TYPE_CHECKING imports count)."""

    importer: str
    imported: str
    line: int
    text: str


@dataclass(frozen=True)
class Snapshot:
    modules: frozenset[str]
    imports: tuple[Import, ...]
