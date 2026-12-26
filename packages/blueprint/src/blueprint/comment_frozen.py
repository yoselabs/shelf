from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Protocol, TypeVar

from blueprint import escape_ledger, findings

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date
    from pathlib import Path

TOOL = "comments"
_RULE = "py-schema-docstring"
KEY = f"{TOOL}:{_RULE}"


class Placed(Protocol):
    @property
    def rule(self) -> str: ...
    @property
    def path(self) -> str: ...
    @property
    def line(self) -> int: ...


H = TypeVar("H", bound=Placed)


def measured(hits: Sequence[Placed]) -> findings.Found:
    lines: dict[tuple[str, str], list[str]] = {}
    for hit in hits:
        if hit.rule == _RULE:
            lines.setdefault((KEY, hit.path), []).append(f"{hit.path}:{hit.line}: {hit.rule}")
    return findings.Found(TOOL, {key: tuple(found) for key, found in lines.items()})


def unfrozen(repo: Path, hits: list[H], today: date) -> list[H]:
    record = escape_ledger.recorded_counts(findings.RECORD, findings.text_of(repo, findings.RECORD))
    if not any(rule == KEY for rule, _ in record):
        return hits
    paths = {hit.path for hit in hits}
    held = findings.ledger(findings.counts(measured(hits)))
    view = escape_ledger.View(scope=lambda key: key[0] == KEY and key[1] in paths)
    if escape_ledger.judge(repo, today, held, view).grown:
        return hits
    seen = Counter(hit.path for hit in hits if hit.rule == _RULE)
    return [hit for hit in hits if hit.rule != _RULE or seen[hit.path] > record.get((KEY, hit.path), 0)]
