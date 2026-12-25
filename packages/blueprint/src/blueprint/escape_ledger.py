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
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import approvals, escape_scan, ratchet

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date
    from pathlib import Path

    from blueprint.escape_scan import Key
    from blueprint.listing import FileListing

RECORD = ".config/escapes.json"
LOCK_COMMAND = "blueprint gate escapes --lock"
_MORE = 8  # problems named before "and N more"


def _key(text: str) -> Key:
    rule, _, path = text.partition(" ")
    return rule, path


def _pair_text(key: Key) -> str:
    return f"`{key[0]}` in {key[1]}"


def _recorded_counts(text: str | None) -> dict[Key, int]:
    found = ratchet.read_record(text)
    if isinstance(found, dict):
        return {_key(k): v for k, v in found.items() if isinstance(v, int)}
    message = f"{RECORD} is not a JSON object of numbers ({found.why})"
    raise ValueError(message)


@dataclass(frozen=True)
class Judged:
    """`added` and `grown` need a fix; `stale` and `unlocked` only need the lock."""

    debt: dict[Key, int]  # silencers no approval covers
    added: tuple[str, ...] = ()  # more than the record allows
    grown: tuple[str, ...] = ()  # more than the base allows
    stale: tuple[str, ...] = ()  # the record allows more than there is
    total: int = 0
    recorded: bool = False  # whether the working tree holds a record

    @property
    def problems(self) -> tuple[str, ...]:
        return (*self.added, *self.grown, *self.stale)


def _ceiling(repo: Path, base: str, moved: Mapping[str, str], keys: set[Key]) -> dict[Key, int]:
    """The most the base lets each key hold, under the path the file has now."""
    # A new file under a name a rename left behind starts from nothing: the count went with the renamed file.
    left = set(moved.values()) - set(moved)
    old = {key: (key[0], moved.get(key[1], "" if key[1] in left else key[1])) for key in keys}
    text = escape_scan.file_at(repo, base, RECORD)
    held = _recorded_counts(text) if text is not None else escape_scan.at_commit(repo, base, {path for _, path in old.values()})
    return {key: held.get(was, 0) for key, was in old.items()}


def judge(repo: Path, today: date, files: FileListing | None = None) -> Judged:
    """Set the silencers of the working tree against the record, the record against the base. Raises ValueError when it cannot."""
    found = escape_scan.measure(repo, files)
    granted = approvals.granted(repo, today)
    debt = {key: n - granted.get(key, 0) for key, n in sorted(found.items()) if n > granted.get(key, 0)}
    unused = tuple(
        f"approval of {_pair_text(key)} grants {n}, the file holds {found[key]}: lower its count"
        for key, n in sorted(granted.items())
        if not key[0].startswith(("plugin-off:", "preset:")) and n > found[key]
    )
    path = repo / RECORD
    written = _recorded_counts(path.read_text(encoding="utf-8")) if path.is_file() else {}
    base = escape_scan.base_of(repo)
    if base is None:
        if not debt and not written:
            return Judged(debt, stale=unused, total=found.total(), recorded=path.is_file())
        why = "no base to compare with (no default branch or upstream): fetch it"
        return Judged(debt, grown=(why,), stale=unused, total=found.total(), recorded=path.is_file())
    moved = escape_scan.renamed(repo, base)
    new_of = {old: new for new, old in moved.items()}
    record = {(rule, new_of.get(file, file)): n for (rule, file), n in written.items()}
    ceiling = _ceiling(repo, base, moved, set(record) | set(debt))
    added = tuple(f"{_pair_text(k)}: {n}, allowed {record.get(k, 0)}" for k, n in debt.items() if n > record.get(k, 0))
    grown = tuple(f"{_pair_text(k)}: record {n}, the base allows {ceiling[k]}" for k, n in sorted(record.items()) if n > ceiling[k])
    over = tuple(f"{_pair_text(k)}: {n}, the base allows {ceiling[k]}" for k, n in debt.items() if n > ceiling[k] and n > record.get(k, 0))
    stale = tuple(f"{_pair_text(k)}: record {n}, the file holds {debt.get(k, 0)}" for k, n in sorted(record.items()) if n > debt.get(k, 0))
    stale += tuple(f"{_pair_text(k)}: recorded under its old path" for k in sorted(set(written) - set(record)))
    return Judged(debt, added, grown or over, stale + unused, found.total(), path.is_file())


def summary(lines: tuple[str, ...]) -> str:
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")


def lock(repo: Path, judged: Judged) -> bool:
    """Write the record as what there is now; False, writing nothing, when anything is above what the base or the record allows."""
    if judged.grown or (judged.recorded and judged.added):
        return False
    path = repo / RECORD
    record = {f"{rule} {file}": n for (rule, file), n in judged.debt.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def command(repo: Path, today: date, *, lock_it: bool) -> tuple[int, list[str]]:
    """`(exit code, lines)` of `blueprint gate escapes`."""
    try:
        judged = judge(repo, today)
        if lock_it and lock(repo, judged):
            return 0, [f"escapes: {RECORD} holds {sum(judged.debt.values())} silencers in {len(judged.debt)} (rule, file) pairs"]
    except ValueError as exc:
        return 2, [f"escapes: {exc}"]
    problems = (*judged.grown, *judged.added) if lock_it else judged.problems
    if problems:
        refused = ["escapes: refused, the record only shrinks"] if lock_it else []
        return 1, [*refused, *(f"escapes: {p}" for p in problems)]
    return 0, [f"escapes: {judged.total} silencers, none above the record"]
