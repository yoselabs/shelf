from __future__ import annotations

import shlex
from datetime import date
from typing import TYPE_CHECKING

from blueprint import coverage_lint, hidden_files, owner_card, stack_descriptions
from blueprint.concerns.layout import structure
from blueprint.engine import ownership
from blueprint.model import FixedBy

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.owner_card import Card, Option
    from blueprint.tally import Row

_SHOWN = 4
_WAIVER_FILE = ".config/blueprint.toml"


def _more(items: Sequence[str]) -> tuple[str, ...]:
    return (*items[:_SHOWN], *((f"and {len(items) - _SHOWN} more",) if len(items) > _SHOWN else ()))


def _waive_row(row: Row, today: date, consequence: str) -> Option:
    return owner_card.Option("waive with an expiry", consequence, owner_card.waiver(row.id, today))


def _structure(row: Row, repo: Path, env: Mapping[str, str], today: date) -> Card:
    problems = structure.scan(coverage_lint.context(repo, env))
    options: list[Option] = []
    if problems:
        options.append(owner_card.Option("fix the layout as the standard says", "the row turns green", row.remediation))
    options.append(_waive_row(row, today, "the row waits until the date; the layout stays as it is"))
    return owner_card.Card(
        row.id,
        f"{len(problems)} layout problem(s)",
        _more(problems),
        tuple(options),
        f"{_WAIVER_FILE} (a waiver); a move is its own commit",
    )


def _close_edit(repo: Path, hider: hidden_files.Hider) -> str:
    holding = ownership.owner(hider.subject, stack_descriptions.parts(repo, "node"))
    folder = holding.folder if holding and holding.folder != "." else ""
    if hider.kind.startswith("biome"):
        config = next((f"{folder}/{n}" for n in ("biome.jsonc", "biome.json") if (repo / folder / n).is_file()), f"{folder}/biome.json")
        inside = hider.subject.removeprefix(f"{folder}/")
        if hider.kind == "biome includes negation":
            return f'remove "!{inside}" from files.includes in {config}'
        return f'add "{inside.removesuffix("/*")}/**" to files.includes in {config} (`blueprint apply` does this)'
    if hider.kind.startswith("ruff"):
        return f"remove {hider.subject} from the ruff exclude list in its pyproject.toml"
    return f"remove the ignore that hides {hider.subject} ({hider.kind})"


def _hidden(row: Row, repo: Path, today: date) -> Card:
    hiders = hidden_files.unreasoned(repo)
    issues = [line for line in hidden_files.problems(repo, today) if line.startswith(hidden_files.ALLOW_FILE) or "cannot judge" in line]
    seen = [f"{h.subject} ({h.kind})" for h in hiders] + issues
    entries = [
        shlex.join(["blueprint", "exception", "add", "allow", h.subject, "--reason", "<why this is not code>"]) for h in hiders[:_SHOWN]
    ]
    options = []
    if entries:
        options.append(
            owner_card.Option(
                "allow it, with a reason",
                "the files stay outside the lint and type gates, on record",
                "\n".join(entries) + '; ask the owner in chat, then `blueprint exception yes <id> --said "<their words>"`',
            )
        )
        options.append(
            owner_card.Option(
                "close the exclusion",
                "the files are linted and typed; the gate may report new findings",
                "\n".join(_close_edit(repo, h) for h in hiders[:_SHOWN]),
            )
        )
    if issues:
        options.append(
            owner_card.Option(
                "fix the allow file", "the row reads the entry again", "blueprint exception list; blueprint exception no <id>"
            )
        )
    return owner_card.Card(
        row.id, f"{len(seen)} finding(s): a file is kept out of the gates", _more(seen), tuple(options), hidden_files.ALLOW_FILE
    )


def cards(repo: Path, env: Mapping[str, str], rows: Sequence[Row], today: date | None = None) -> dict[str, str]:
    day = today or date.today()  # noqa: DTZ011
    out: dict[str, str] = {}
    for row in rows:
        if not (row.verdict.is_bad and row.fixed_by is FixedBy.OWNER):
            continue
        if row.id == "layout.service-structure":
            out[row.id] = owner_card.render(_structure(row, repo, env, day))
        elif row.id == "stack.hidden-files":
            out[row.id] = owner_card.render(_hidden(row, repo, day))
    return out
