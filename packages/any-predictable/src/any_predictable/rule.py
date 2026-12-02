"""The rule: a public function a finder picks has no Hypothesis test in its package's tests. The consumer owns the rows."""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_arch import Rule

from any_predictable.finders import CODES, hits
from any_predictable.tested import tested_names

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from datetime import date
    from pathlib import Path

    from any_arch import Hit, Row, Source

SRC_SCOPE = ("packages/*/src/**/*.py",)


def fix_text(codes: Iterable[str]) -> str:
    """The failure message for an AI reader: what a row key means, how to resolve it, then one property sentence per code."""
    head = (
        "a public function calls for a Hypothesis property test and its package's tests/ has none. Each key is "
        "path:function#CODE; read the function, then add a test in packages/<pkg>/tests/ decorated with hypothesis.given "
        "(pytest-bdd's given does not count) that names the function. If it takes no free input or cannot be a property, add a "
        "row with a reason and a date, never a bare skip."
    )
    lines = [head]
    lines.extend(f"{code}, the function {CODES[code].title}. {CODES[code].hint}" for code in codes)
    return "\n".join(lines)


def rule(
    root: Path,
    table: Mapping[str, Row],
    *,
    codes: tuple[str, ...] = tuple(CODES),
    kinds: tuple[str, ...] = ("debt", "outcome"),
    debt_until: date | None = None,
    scope: tuple[str, ...] = SRC_SCOPE,
) -> Rule:
    """The Hypothesis-needed rule over `root`; `table` is the consumer's rows, keyed `path:function#CODE`.

    The package tests are read once, on the first file the finder sees, so a test planted under `root` counts.
    """
    tested: dict[str, set[str]] = {}

    def find(source: Source) -> Iterable[Hit]:
        if not tested:
            tested.update(tested_names(root))
        covered = tested.get(source.package, set())
        for fn, code in hits(source.tree, codes):
            if fn.name not in covered:
                yield f"{source.rel}:{fn.name}#{code}", fn.lineno

    return Rule("hypothesis-needed", fix_text(codes), find, table, kinds, scope, debt_until)
