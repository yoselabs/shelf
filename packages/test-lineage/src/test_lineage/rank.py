"""Rank functions by the unit tests aimed at them."""

from __future__ import annotations

import collections
from dataclasses import dataclass, field
from pathlib import Path  # noqa: TC003 — in the public signature

from .attribution import act_target, bodies_of_tests
from .shape import Shape, functions


@dataclass(frozen=True)
class Ranked:
    key: str  # `file::qual`, file relative to the root
    shape: Shape
    aimed: int
    tests: list[str] = field(default_factory=list)


def code_shapes(root: Path, src: str, packages: list[str]) -> dict[str, Shape]:
    out: dict[str, Shape] = {}
    for pkg in packages:
        for p in sorted((root / src / pkg).rglob("*.py")):
            rel = p.relative_to(root).as_posix()
            for q, s in functions(p.read_text(encoding="utf-8")).items():
                out[f"{rel}::{q}"] = s
    return out


def default_packages(root: Path, src: str) -> list[str]:
    return sorted(p.name for p in (root / src).iterdir() if p.is_dir() and (p / "__init__.py").exists())


def rank(root: Path, tests: str = "tests", src: str = "src", packages: list[str] | None = None) -> list[Ranked]:
    """Every function of `root/src/<packages>`, most-aimed first (ties: more fan-out first, then key); zero-aimed last."""
    pkgs = packages or default_packages(root, src)
    fns = code_shapes(root, src, pkgs)
    keys = set(fns)
    by_target: dict[str, list[str]] = collections.defaultdict(list)
    for test, body in bodies_of_tests(root, tests, src, pkgs).items():
        target = act_target(body, keys)
        if target:
            by_target[target].append(test)
    rows = [Ranked(k, s, len(by_target.get(k, ())), sorted(by_target.get(k, ()))) for k, s in fns.items()]
    return sorted(rows, key=lambda r: (-r.aimed, -r.shape.fanout, r.key))
