from __future__ import annotations

import shlex
from dataclasses import dataclass
from datetime import date, timedelta

WAIVER_DAYS = 60
_LETTERS = "ABCD"


@dataclass(frozen=True)
class Option:
    label: str
    consequence: str
    action: str


@dataclass(frozen=True)
class Card:
    row: str
    finding: str
    evidence: tuple[str, ...]
    options: tuple[Option, ...]
    records: str


def waiver_until(today: date) -> str:
    return (today + timedelta(days=WAIVER_DAYS)).isoformat()


def waiver(row: str, today: date) -> str:
    until = today + timedelta(days=WAIVER_DAYS)
    return shlex.join(
        [
            "blueprint",
            "exception",
            "add",
            "waiver",
            row,
            "--reason",
            "<why it waits>",
            "--since",
            today.isoformat(),
            "--until",
            until.isoformat(),
        ]
    )


def render(card: Card) -> str:
    lines = [f"{card.row}: {card.finding}", *(f"  - {item}" for item in card.evidence)]
    for letter, option in zip(_LETTERS, card.options, strict=False):
        lines += [
            f"  {letter}. {option.label}: {option.consequence}",
            *(f"     do: {part}" if i == 0 else f"         {part}" for i, part in enumerate(option.action.splitlines())),
        ]
    lines.append(f"  records: {card.records}")
    return "\n".join(lines)
