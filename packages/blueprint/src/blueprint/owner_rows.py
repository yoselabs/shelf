"""The cards of the owner rows (shelf-nbmm.186): each row's facts become one `owner_card.Card`; `owner_card.render` draws them all.

Rows with a card: `layout.service-structure`, `stack.hidden-files`, and a Vite profile's `tests` row. Any other owner row keeps
its one line. A card states what the owner's yes implies; the agent writes it afterwards, `decided_by` included (ADR 0042).
"""

from __future__ import annotations

import posixpath
from datetime import date
from typing import TYPE_CHECKING

from blueprint import coverage_lint, hidden_files, node_gate, owner_card
from blueprint.concerns.layout import structure
from blueprint.model import FixedBy
from blueprint.profile import load_state

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.owner_card import Card, Option
    from blueprint.runner import Row

_SHOWN = 4
_WAIVER_FILE = ".config/blueprint.toml"
_UNPROVEN = "unproven-standard: "


def _more(items: Sequence[str]) -> tuple[str, ...]:
    return (*items[:_SHOWN], *((f"and {len(items) - _SHOWN} more",) if len(items) > _SHOWN else ()))


def _waive_row(row: Row, today: date, consequence: str) -> Option:
    return owner_card.Option("waive with an expiry", consequence, f"add to {_WAIVER_FILE}:\n{owner_card.waiver(row.id, today)}")


def _structure(row: Row, repo: Path, env: Mapping[str, str], today: date) -> Card:
    problems, strays = structure.scan(coverage_lint.context(repo, env))
    options: list[Option] = []
    if strays:
        moves = [f"git mv {path} {posixpath.join(service if service != '.' else '', 'scripts')}/" for service, path in strays[:_SHOWN]]
        more = [f"and {len(strays) - _SHOWN} more"] if len(strays) > _SHOWN else []
        options.append(
            owner_card.Option(
                "move the stray files into scripts/",
                "a folder the row already allows; paths in package.json and the justfile follow the move",
                "\n".join([*moves, *more]),
            )
        )
    if len(problems) > len(strays):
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
    """The edit that closes one exclusion, in the file that holds it."""
    nodes = [m.path for m in load_state(repo).modules if m.stack == "node" and hider.subject.startswith(f"{m.path}/")]
    folder = max(nodes, key=len) if nodes else ""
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
    entries = [f'"{h.subject}" = {{ reason = "<why this is not code>" }}  # `until = YYYY-MM-DD` makes it expire' for h in hiders[:_SHOWN]]
    options = []
    if entries:
        options.append(
            owner_card.Option(
                "allow it, with a reason",
                "the files stay outside the lint and type gates, on record",
                f"add to {hidden_files.ALLOW_FILE}:\n[allow]\n" + "\n".join(entries),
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
                "fix the allow file", "the row reads the entry again", f"edit or delete the entry in {hidden_files.ALLOW_FILE}"
            )
        )
    return owner_card.Card(
        row.id, f"{len(seen)} finding(s): a file is kept out of the gates", _more(seen), tuple(options), hidden_files.ALLOW_FILE
    )


def _vite_tests(row: Row, repo: Path, today: date) -> Card:
    root = row.concern.partition("@")[2] or next(iter(node_gate.vite_folders(repo)), ".")
    flag = "" if root == "." else f" --dir {root}"
    seen = row.evidence.removeprefix(_UNPROVEN)
    options = (
        owner_card.Option(
            "add vitest",
            "the gate runs the tests on the build's own pipeline; hand-written suites need porting",
            f"pnpm{flag} add -D vitest\nadd vitest.config.ts with mergeConfig(viteConfig, defineConfig({{ test: {{}} }})) in {root}",
        ),
        _waive_row(row, today, "the gate runs no vitest until the date; a missing runner also waits under stack.node.tests"),
    )
    return owner_card.Card(
        row.id, f"no vitest in {root}", (seen[:200],), options, f"{_WAIVER_FILE} (a waiver); package.json and vitest.config in {root}"
    )


def cards(repo: Path, env: Mapping[str, str], rows: Sequence[Row], today: date | None = None) -> dict[str, str]:
    """Row id -> its rendered card, for each failing owner row that has one."""
    day = today or date.today()  # noqa: DTZ011 -- an expiry is a calendar date in the owner's zone
    out: dict[str, str] = {}
    for row in rows:
        if not (row.verdict.is_bad and row.fixed_by is FixedBy.OWNER):
            continue
        if row.id == "layout.service-structure":
            out[row.id] = owner_card.render(_structure(row, repo, env, day))
        elif row.id == "stack.hidden-files":
            out[row.id] = owner_card.render(_hidden(row, repo, day))
        elif row.concern.partition("@")[0] == "framework/vite" and row.id.endswith(".tests"):
            out[row.id] = owner_card.render(_vite_tests(row, repo, day))
    return out
