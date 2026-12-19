"""The `Rule`s the `tests/test_arch_*.py` modules declare, held to the repo here instead of inside a pytest worker.

Each such module keeps its rule and the planted self-tests that prove the rule sees what it claims to; the one test that ran the rule
over the whole tree is gone, and this scan runs it. A rule is any module-level `any_arch.Rule` (what
`python -m any_arch` reads too); a module with its own whole-repo check defines `scan(root) -> list[str]`, its problems, run the same way.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

from any_arch import Rule, check

if TYPE_CHECKING:
    from pathlib import Path


def problems(root: Path) -> list[str]:
    """One block per rule the tree breaks; the modules are those of `root/tests`, loaded as the `tests` package."""
    found: list[str] = []
    for path in sorted((root / "tests").glob("test_arch_*.py")):
        module = importlib.import_module(f"tests.{path.stem}")
        if callable(own := getattr(module, "scan", None)):
            found += [f"{path.name}: {problem}" for problem in own(root)]
        for rule in (value for value in vars(module).values() if isinstance(value, Rule)):
            try:
                check(rule, root)
            except AssertionError as error:
                found.append(f"{path.name}: {error}")
    return found
