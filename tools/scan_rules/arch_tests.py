from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

from any_arch import Rule, check

if TYPE_CHECKING:
    from pathlib import Path


def modules(root: Path) -> list[str]:
    return sorted(path.stem for path in (root / "tests").glob("test_arch_*.py"))


def module_problems(root: Path, stem: str) -> list[str]:
    module = importlib.import_module(f"tests.{stem}")
    found: list[str] = []
    if callable(own := getattr(module, "scan", None)):
        found += [f"{stem}.py: {problem}" for problem in own(root)]
    for rule in (value for value in vars(module).values() if isinstance(value, Rule)):
        try:
            check(rule, root)
        except AssertionError as error:
            found.append(f"{stem}.py: {error}")
    return found


def problems(root: Path) -> list[str]:
    return [problem for stem in modules(root) for problem in module_problems(root, stem)]
