"""Build the versioned JSON report: run every detector once over one import graph and label every section `basis: static`."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

from . import detect, graph, tests_scan
from .units import Layout

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from .model import CompositionRoot, Report, RootsSection, Section

T = TypeVar("T")

SCHEMA_VERSION = 1

NOTE = (
    "Every number here comes from static import statements (lazy and TYPE_CHECKING imports included; importlib, string plugin names "
    "and files loaded by path are invisible). Static closure is an upper bound on what runs, never a test-selection key: "
    "measure reach by coverage before using any of it to choose tests. Slice names and layers are the folder structure, not a judgement."
)


def discover_packages(roots: Sequence[Path]) -> list[str]:
    """The top-level packages (folders with an `__init__.py`) directly under the roots."""
    return sorted({d.name for root in roots for d in root.iterdir() if d.is_dir() and (d / "__init__.py").is_file()})


def default_test_dirs(roots: Sequence[Path]) -> list[Path]:
    found = {c.resolve(): c for root in roots for c in (root / "tests", root.parent / "tests") if c.is_dir()}
    return [found[key] for key in sorted(found)]


def _section(items: list[T]) -> Section[T]:
    return {"basis": "static", "count": len(items), "items": items}


def _roots(items: list[CompositionRoot], bases: list[str]) -> RootsSection:
    return {"basis": "static", "count": len(items), "items": items, "shared_base_layers": bases}


def build_report(roots: Sequence[Path], packages: Sequence[str] | None = None, tests: Sequence[Path] | None = None) -> Report:
    names = sorted(packages) if packages else discover_packages(roots)
    snapshot = graph.load(roots, names)
    layout = Layout(snapshot.modules)
    test_dirs = list(tests) if tests is not None else default_test_dirs(roots)
    test_imports, unparsed = tests_scan.scan(test_dirs)
    cross = detect.cross_unit_imports(snapshot, layout)
    bases = detect.shared_base_layers(snapshot, layout)
    return {
        "schema_version": SCHEMA_VERSION,
        "basis": "static",
        "note": NOTE,
        "packages": names,
        "totals": {
            "basis": "static",
            "modules": len(snapshot.modules),
            "import_statements": len(snapshot.imports),
            "test_files_scanned": len({f for files in test_imports.values() for f in files}),
            "test_files_unparsed": unparsed,
        },
        "module_cycles": _section(detect.module_cycles(snapshot)),
        "folder_cycles": _section(detect.folder_cycles(cross)),
        "hubs": _section(detect.hubs(cross)),
        "prefix_groups": _section(detect.prefix_groups(layout)),
        "composition_roots": _roots(detect.composition_roots(snapshot, layout, test_imports, bases), bases),
        "contracts": _section(detect.contracts(cross)),
    }
