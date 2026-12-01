"""Find the structure clots of a Python code base without opinions, on grimp.

`build_report(roots, packages)` returns one versioned dict: cycles between modules and between folders, fan-in hubs, flat prefix
groups, composition roots with the test files importing them, and the import lines a drafted import-linter `independence` or
`layers` contract would flag. Every section says `basis: static`: static imports are an upper bound, never a test-selection key.
`render_markdown(report)` is the short summary; `ANTIPATTERNS` is the catalog of what the detectors look for, as data.
"""

from __future__ import annotations

from .catalog import ANTIPATTERNS
from .render import render_markdown
from .report import SCHEMA_VERSION, build_report
from .thresholds import THRESHOLDS

__all__ = ["ANTIPATTERNS", "SCHEMA_VERSION", "THRESHOLDS", "build_report", "render_markdown"]
