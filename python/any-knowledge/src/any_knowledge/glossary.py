from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_knowledge import term_table

if TYPE_CHECKING:
    from pathlib import Path

PATHS = ("CONTEXT.md", "docs/glossary.md")
HEADER = ("Term", "Meaning")
HEADING = "Partial glossary (term and meaning only):\n"
DEFAULT_BUDGET = 2000


@dataclass(frozen=True)
class Term:
    name: str
    meaning: str
    heading: str


def terms(text: str) -> list[Term]:
    found: list[Term] = []
    for table in term_table.tables(text, HEADER):
        for row in table.rows:
            if not row[1]:
                message = f"term {row[0]!r} under '{table.heading}' has no meaning"
                raise term_table.TableError(message)
            found.append(Term(row[0], row[1], table.heading))
    return found


def path(repo: Path) -> Path | None:
    return next((p for p in (repo / name for name in PATHS) if p.is_file()), None)


def problems(repo: Path) -> list[str]:
    file = path(repo)
    if file is None:
        return []
    try:
        found = terms(file.read_text(encoding="utf-8"))
    except term_table.TableError as error:
        return [f"{file.relative_to(repo)}: {error}"]
    counts = Counter(t.name.casefold() for t in found)
    return [
        f"{file.relative_to(repo)}: term {t.name!r} is defined {counts[t.name.casefold()]} times" for t in _first_of_each(found, counts)
    ]


def _first_of_each(found: list[Term], counts: Counter[str]) -> list[Term]:
    seen: set[str] = set()
    out: list[Term] = []
    for t in found:
        key = t.name.casefold()
        if counts[key] > 1 and key not in seen:
            seen.add(key)
            out.append(t)
    return out


def extract(text: str, *, budget: int = DEFAULT_BUDGET, priority: tuple[str, ...] = (), last_heading: str = "", note: str = "") -> str:
    found = terms(text)
    if not found:
        message = "No glossary term tables"
        raise ValueError(message)
    tail = f"\n{note}\n" if note else ""

    def rank(term: Term) -> tuple[int, int]:
        if term.name in priority:
            return (0, priority.index(term.name))
        return (2 if last_heading and term.heading == last_heading else 1, 0)

    out = HEADING
    for term in sorted(found, key=rank):
        line = f"{term.name}: {term.meaning}\n"
        if len((out + line + tail).encode("utf-8")) <= budget:
            out += line
    if out == HEADING:
        message = "No complete glossary definition fits the extract"
        raise ValueError(message)
    return out + tail
