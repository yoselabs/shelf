"""The shrink-only record of the silencers a repo already had (`.config/escapes.json`), and its judgement.

    {"noqa:PLC0415 src/app/cli.py": 2, "shellcheck:SC2086 bin/run.sh": 1}

A file may hold a rule's silencer as often as this record says, plus what an owner's `[[approval]]` grants. The record holds what
no approval covers, exactly: growth fails, and so does a count left above what the file holds (it would let a new one in).
`blueprint gate escapes --lock` writes it and only ever lowers it.

The record never exceeds its copy at the base commit (the merge-base with the default branch). Where the base has no record yet
(adoption), it never exceeds what the base's own files held: so a silencer added on a branch is never baselined, and deleting the
record wins nothing. A renamed file takes its count with it. With no base to compare with, a record fails.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING

from blueprint import approvals, constructs, escape_scan, ratchet

if TYPE_CHECKING:
    from collections import Counter
    from collections.abc import Callable, Iterable, Mapping
    from datetime import date
    from pathlib import Path

    from blueprint.escape_scan import Key
    from blueprint.listing import FileListing

RECORD = ".config/escapes.json"
CONSTRUCTS = constructs.RECORD
LOCK_COMMAND = "blueprint gate escapes --lock"
_UNBOUNDED = sys.maxsize
_ADOPTED = sys.maxsize - 1  # no record at the base and no way to count it: the first one written is the start
_MORE = 8  # problems named before "and N more"


def _key(text: str) -> Key:
    rule, _, path = text.partition(" ")
    return rule, path


def _pair_text(key: Key) -> str:
    return f"`{key[0]}` in {key[1]}"


def recorded_counts(record: str, text: str | None) -> dict[Key, int]:
    """The counts of a record file's content (None: no file)."""
    found = ratchet.read_record(text)
    if isinstance(found, dict):
        return {_key(k): v for k, v in found.items() if isinstance(v, int)}
    message = f"{record} is not a JSON object of numbers ({found.why})"
    raise ValueError(message)


# The `[[approval]]` rules that grant no silencer and no construct.
_SWITCHES = ("ban:", "plugin-off:", "floor:", "ignore:", "ruff:", "pyrefly:")


@dataclass(frozen=True)
class Ledger:
    """One shrink-only record: its file, how the tree and a commit are counted, and which approval rules are its own."""

    record: str
    lock_command: str
    measure: Callable[[Path, FileListing | None], Counter[Key]]
    at_commit: Callable[[Path, str, Iterable[str]], Counter[Key]] | None  # None: the base cannot be counted
    owns: Callable[[str], bool]
    # keys this ledger lets start above the base's record (given what the base recorded): none, but for rules a new floor brought
    unbounded: Callable[[Path, str, Mapping[Key, int]], Callable[[Key], bool]] = field(default=lambda _r, _b, _h: lambda _k: False)


SILENCERS = Ledger(
    RECORD,
    "blueprint gate escapes --lock",
    escape_scan.measure,
    escape_scan.at_commit,
    lambda rule: not rule.startswith(_SWITCHES) and rule not in constructs.RULES,
)
CONSTRUCT_LEDGER = Ledger(
    constructs.RECORD,
    "blueprint gate escapes --lock",
    lambda repo, _files: constructs.measure(repo),
    constructs.at_commit,
    lambda rule: rule in constructs.RULES,
)


class History:
    """The base commit and its renames, asked of git once however many ledgers are judged."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo

    @cached_property
    def base(self) -> str | None:
        return escape_scan.base_of(self.repo)

    @cached_property
    def moved(self) -> dict[str, str]:
        return escape_scan.renamed(self.repo, self.base) if self.base else {}


@dataclass(frozen=True)
class Judged:
    """`added` and `grown` need a fix; `stale` and `unlocked` only need the lock."""

    debt: dict[Key, int]  # silencers no approval covers
    added: tuple[str, ...] = ()  # more than the record allows
    grown: tuple[str, ...] = ()  # more than the base allows
    stale: tuple[str, ...] = ()  # the record allows more than there is
    new_rules: tuple[str, ...] = ()  # of `added`, the ones a lock may still record
    total: int = 0
    recorded: bool = False  # whether the working tree holds a record

    @property
    def problems(self) -> tuple[str, ...]:
        return (*self.added, *self.grown, *self.stale)


def _ceiling(ledger: Ledger, repo: Path, base: str, moved: Mapping[str, str], keys: set[Key]) -> dict[Key, int]:
    """The most the base lets each key hold, under the path the file has now."""
    # A new file under a name a rename left behind starts from nothing: the count went with the renamed file.
    left = set(moved.values()) - set(moved)
    old = {key: (key[0], moved.get(key[1], "" if key[1] in left else key[1])) for key in keys}
    text = escape_scan.file_at(repo, base, ledger.record)
    if text is None and ledger.at_commit is None:
        return dict.fromkeys(old, _ADOPTED)
    count = ledger.at_commit
    held = recorded_counts(ledger.record, text) if text is not None or count is None else count(repo, base, {p for _, p in old.values()})
    free = ledger.unbounded(repo, base, held) if text is not None else lambda _key: False
    return {key: _UNBOUNDED if free(key) else held.get(was, 0) for key, was in old.items()}


def judge(
    repo: Path,
    today: date,
    files: FileListing | None = None,
    ledger: Ledger = SILENCERS,
    *,
    scope: Callable[[Key], bool] | None = None,
    history: History | None = None,
) -> Judged:
    """Set the counts of the working tree against the record, the record against the base. Raises ValueError when it cannot."""
    found = ledger.measure(repo, files)
    granted = approvals.granted(repo, today)
    debt = {key: n - granted.get(key, 0) for key, n in sorted(found.items()) if n > granted.get(key, 0)}
    unused = tuple(
        f"approval of {_pair_text(key)} grants {n}, the file holds {found[key]}: lower its count"
        for key, n in sorted(granted.items())
        if ledger.owns(key[0]) and n > found[key] and (scope is None or scope(key))
    )
    path = repo / ledger.record
    written = recorded_counts(ledger.record, path.read_text(encoding="utf-8")) if path.is_file() else {}
    history = history or History(repo)
    base = history.base
    if base is None:
        if not debt and not written:
            return Judged(debt, stale=unused, total=found.total(), recorded=path.is_file())
        why = "no base to compare with (no default branch or upstream): fetch it"
        return Judged(debt, grown=(why,), stale=unused, total=found.total(), recorded=path.is_file())
    moved = history.moved
    new_of = {old: new for new, old in moved.items()}
    record = {(rule, new_of.get(file, file)): n for (rule, file), n in written.items()}
    ceiling = _ceiling(ledger, repo, base, moved, set(record) | set(debt))
    added = tuple(f"{_pair_text(k)}: {n}, allowed {record.get(k, 0)}" for k, n in debt.items() if n > record.get(k, 0))
    grown = tuple(f"{_pair_text(k)}: record {n}, the base allows {ceiling[k]}" for k, n in sorted(record.items()) if n > ceiling[k])
    over = tuple(f"{_pair_text(k)}: {n}, the base allows {ceiling[k]}" for k, n in debt.items() if n > ceiling[k] and n > record.get(k, 0))
    stale = tuple(
        f"{_pair_text(k)}: record {n}, the file holds {debt.get(k, 0)}"
        for k, n in sorted(record.items())
        if n > debt.get(k, 0) and (scope is None or scope(k))
    )
    stale += tuple(f"{_pair_text(k)}: recorded under its old path" for k in sorted(set(written) - set(record)))
    new_rules = tuple(
        f"{_pair_text(k)}: {n}, allowed {record.get(k, 0)}" for k, n in debt.items() if n > record.get(k, 0) and ceiling[k] == _UNBOUNDED
    )
    return Judged(debt, added, grown or over, stale + unused, new_rules, found.total(), path.is_file())


def summary(lines: tuple[str, ...]) -> str:
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")


def lock(repo: Path, judged: Judged, ledger: Ledger = SILENCERS) -> bool:
    """Write the record as what there is now; False, writing nothing, when anything is above what the base or the record allows."""
    if judged.grown or (judged.recorded and set(judged.added) - set(judged.new_rules)):
        return False
    path = repo / ledger.record
    if not judged.debt and not judged.recorded and ledger is not SILENCERS:
        return True
    record = {f"{rule} {file}": n for (rule, file), n in judged.debt.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def command(repo: Path, today: date, *, lock_it: bool) -> tuple[int, list[str]]:
    """`(exit code, lines)` of `blueprint gate escapes`: the silencers, then the counted constructs."""
    code, lines = 0, list[str]()
    for ledger, what in ((SILENCERS, "silencers"), (CONSTRUCT_LEDGER, "counted constructs")):
        try:
            judged = judge(repo, today, ledger=ledger)
            if lock_it and lock(repo, judged, ledger):
                lines.append(f"escapes: {ledger.record} holds {sum(judged.debt.values())} {what} in {len(judged.debt)} (rule, file) pairs")
                continue
        except ValueError as exc:
            return 2, [*lines, f"escapes: {exc}"]
        problems = (*judged.grown, *judged.added) if lock_it else judged.problems
        if problems:
            refused = [f"escapes: refused, {ledger.record} only shrinks"] if lock_it else []
            code, lines = 1, [*lines, *refused, *(f"escapes: {p}" for p in problems)]
        else:
            lines.append(f"escapes: {judged.total} {what}, none above the record")
    return code, lines
