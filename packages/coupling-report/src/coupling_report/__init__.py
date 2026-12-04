"""Find the structure clots of a Python code base without opinions, on grimp.

`build_report(roots, packages)` returns one versioned dict: cycles between modules and between folders, fan-in hubs, flat prefix
groups, composition roots with the test files importing them, and the import lines a drafted import-linter `independence` or
`layers` contract would flag. Every section says `basis: static`: static imports are an upper bound, never a test-selection key.
`slice_contracts(...)` drafts one import-linter `protected` contract per folder into a managed region of the config; `check_ceiling`
and `check_strict` keep the config's `ignore_imports` exceptions from ever growing. `render_markdown(report)` is the short summary;
`ANTIPATTERNS` is the catalog of what the detectors look for, as data.
"""

from __future__ import annotations

from .catalog import ANTIPATTERNS
from .ceiling import CeilingError, check_ceiling, check_strict, exception_lists
from .render import render_markdown
from .report import SCHEMA_VERSION, build_report
from .slices import slice_contracts
from .thresholds import THRESHOLDS

__all__ = [
    "ANTIPATTERNS",
    "SCHEMA_VERSION",
    "THRESHOLDS",
    "CeilingError",
    "build_report",
    "check_ceiling",
    "check_strict",
    "exception_lists",
    "render_markdown",
    "slice_contracts",
]
