"""The grimp adapter: build the import graph of the named packages and return it as a `Snapshot`. The only module that imports grimp."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING

import grimp

from .model import Import, Snapshot

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence
    from pathlib import Path


@contextmanager
def _on_path(roots: Sequence[Path]) -> Generator[None]:
    added = [str(r) for r in roots]
    sys.path[:0] = added
    try:
        yield
    finally:
        for entry in added:
            sys.path.remove(entry)


def load(roots: Sequence[Path], packages: Sequence[str]) -> Snapshot:
    """The modules and import statements of `packages`, found under `roots`; external packages are left out; nothing is imported or run."""
    with _on_path(roots):
        graph = grimp.build_graph(*packages, include_external_packages=False)
    modules = frozenset(graph.modules)
    imports = [
        Import(importer, imported, detail["line_number"], detail["line_contents"].strip())
        for importer in sorted(modules)
        for imported in sorted(graph.find_modules_directly_imported_by(importer))
        for detail in graph.get_import_details(importer=importer, imported=imported)
    ]
    return Snapshot(modules, tuple(imports))
