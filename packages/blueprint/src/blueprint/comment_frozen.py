from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Protocol, TypeVar

from blueprint import code_files, escape_ledger, findings

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date
    from pathlib import Path

TOOL = "comments"
_SCHEMA_RULE = "py-schema-docstring"
_PREFIX = f"{TOOL}:"


class Placed(Protocol):
    @property
    def rule(self) -> str: ...
    @property
    def path(self) -> str: ...
    @property
    def line(self) -> int: ...


H = TypeVar("H", bound=Placed)


def _freezable(hit: Placed) -> bool:
    return hit.rule == _SCHEMA_RULE or code_files.is_fixture(hit.path)


def _counted_as(hit: Placed) -> tuple[str, str]:
    return f"{_PREFIX}{hit.rule}", hit.path


def measured(hits: Sequence[Placed]) -> findings.Found:
    lines: dict[tuple[str, str], list[str]] = {}
    for hit in hits:
        if _freezable(hit):
            lines.setdefault(_counted_as(hit), []).append(f"{hit.path}:{hit.line}: {hit.rule}")
    return findings.Found(TOOL, {key: tuple(found) for key, found in lines.items()})


def unfrozen[H: Placed](repo: Path, hits: list[H], today: date) -> list[H]:
    record = escape_ledger.recorded_counts(findings.RECORD, findings.text_of(repo, findings.RECORD))
    if not any(rule.startswith(_PREFIX) for rule, _ in record):
        return hits
    paths = {hit.path for hit in hits}
    held = findings.ledger(findings.counts(measured(hits)))
    view = escape_ledger.View(scope=lambda key: key[0].startswith(_PREFIX) and key[1] in paths)
    if escape_ledger.judge(repo, today, held, view).grown:
        return hits
    seen = Counter(_counted_as(hit) for hit in hits if _freezable(hit))
    return [hit for hit in hits if not _freezable(hit) or seen[_counted_as(hit)] > record.get(_counted_as(hit), 0)]
