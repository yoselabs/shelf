"""One card per owner decision: what was found, 2 to 4 options each with its consequence and the exact edit, where the answer is kept.

Every owner row and every follow-up that needs the owner's word is drawn here and nowhere else, so the owner reads one shape.
A card never decides: an option names the edit an agent makes after the owner's yes, and the file that records the yes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from blueprint.exemption import ExceptionRecord, Shape

WAIVER_DAYS = 60  # inside the 90 days a waiver may run (ADR 0018)
_LETTERS = "ABCD"


@dataclass(frozen=True)
class Option:
    """One way out: what it is, what it costs or gives, and the command or edit it implies."""

    label: str
    consequence: str
    action: str


@dataclass(frozen=True)
class Card:
    """`row`: the row id; `finding`: one line saying what is wrong; `evidence`: the files or entries; `records`: where an answer is kept."""

    row: str
    finding: str
    evidence: tuple[str, ...]
    options: tuple[Option, ...]
    records: str


def waiver_until(today: date) -> str:
    """The last day a waiver written today may hold, as a TOML date."""
    return (today + timedelta(days=WAIVER_DAYS)).isoformat()


def waiver(row: str, today: date) -> str:
    """The waiver an agent writes after the owner's yes, as TOML: dated, with an expiry, never `decided_by` before the yes."""
    until = today + timedelta(days=WAIVER_DAYS)
    return ExceptionRecord(Shape.WAIVER, row, reason="<why it waits>", since=today, until=until).toml()


def render(card: Card) -> str:
    """The card as text, no indent: header, evidence, lettered options (consequence, then `do:`), the records line."""
    lines = [f"{card.row}: {card.finding}", *(f"  - {item}" for item in card.evidence)]
    for letter, option in zip(_LETTERS, card.options, strict=False):
        lines += [
            f"  {letter}. {option.label}: {option.consequence}",
            *(f"     do: {part}" if i == 0 else f"         {part}" for i, part in enumerate(option.action.splitlines())),
        ]
    lines.append(f"  records: {card.records}")
    return "\n".join(lines)
