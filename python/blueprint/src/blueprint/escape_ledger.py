from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TYPE_CHECKING

from blueprint import (
    approvals,
    code_files,
    constructs,
    escape_scan,
    ratchet,
    setting_moves,
    setting_record,
    setting_scan,
    source_paths,
    typescript_programs,
)
from blueprint.escape_scan import Key
from blueprint.tools import floor_biome, floor_pyrefly, floor_ruff, floor_tsc, setting_ignores

if TYPE_CHECKING:
    from collections import Counter
    from collections.abc import Callable, Iterable, Mapping
    from datetime import date
    from pathlib import Path

    from blueprint.listing import FileListing

RECORD = ".config/escapes.json"
CONSTRUCTS = constructs.RECORD
LOCK_COMMAND = "blueprint gate escapes --lock"
SETTINGS_RECORD = setting_record.PATH
_UNBOUNDED = sys.maxsize
_ADOPTED = sys.maxsize - 1
_MORE = 8


def _key(text: str) -> Key:
    rule, _, path = text.partition(" ")
    return rule, path


def _pair_text(key: Key) -> str:
    return f"`{key[0]}` in {key[1]}"


def recorded_counts(record: str, text: str | None) -> dict[Key, int]:
    found = ratchet.read_record(text)
    if isinstance(found, dict):
        return {_key(k): v for k, v in found.items() if isinstance(v, int)}
    message = f"{record} is not a JSON object of numbers ({found.why})"
    raise ValueError(message)


_SWITCHES = (
    "ban:",
    "plugin-off:",
    "floor:",
    setting_ignores.PREFIX,
    "ignore:",
    source_paths.PREFIX,
    f"{floor_ruff.NAME}:",
    f"{floor_pyrefly.NAME}:",
    f"{floor_biome.NAME}:",
    f"{floor_tsc.NAME}:",
    f"{typescript_programs.RULE.split(':', 1)[0]}:",
)


@dataclass(frozen=True)
class Ledger:
    record: str
    lock_command: str
    measure: Callable[[Path, FileListing | None], Counter[Key]]
    at_commit: Callable[[Path, str, Iterable[str]], Counter[Key]] | None
    owns: Callable[[str], bool]
    unbounded: Callable[[Path, str, Mapping[Key, int]], Callable[[Key], bool]] = field(default=lambda _r, _b, _h: lambda _k: False)
    exempt: Callable[[Path, Iterable[Key]], frozenset[Key]] = field(default=lambda _r, _k: frozenset())
    relocated: Callable[[Path, str, Mapping[str, str]], Mapping[Key, Key]] = field(default=lambda _r, _b, _m: dict[Key, Key]())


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


SETTINGS = Ledger(
    SETTINGS_RECORD,
    "blueprint gate escapes --lock",
    setting_scan.measure,
    setting_scan.at_commit,
    lambda rule: rule.startswith(setting_ignores.PREFIX),
    exempt=setting_scan.sample_only,
    relocated=setting_moves.renamed,
)

SOURCE_PATHS = Ledger(
    source_paths.RECORD,
    "blueprint gate escapes --lock",
    source_paths.measure,
    source_paths.at_commit,
    lambda rule: rule.startswith(source_paths.PREFIX),
)

PROGRAMS = Ledger(
    typescript_programs.RECORD,
    LOCK_COMMAND,
    typescript_programs.measure,
    typescript_programs.at_commit,
    lambda rule: rule == typescript_programs.RULE,
)


class History:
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
    debt: dict[Key, int]
    added: tuple[str, ...] = ()
    grown: tuple[str, ...] = ()
    stale: tuple[str, ...] = ()
    new_rules: tuple[str, ...] = ()
    total: int = 0
    recorded: bool = False
    skipped: tuple[str, ...] = ()

    @property
    def problems(self) -> tuple[str, ...]:
        return (*self.added, *self.grown, *self.stale)


def setting_adoption(repo: Path, base: str, text: str | None, keys: set[Key]) -> dict[Key, int]:
    held = recorded_counts(SETTINGS.record, text) if text is not None else {}
    tools = {rule.split(".", 1)[0] for rule, _ in held}
    wanted = {key for key in keys if key[0].split(".", 1)[0] in setting_ignores.NEW_TOOLS - tools}
    historical = setting_scan.at_commit(repo, base, {path for _, path in wanted})
    return {key: historical[key] for key in wanted if historical[key]}


def _ceiling(ledger: Ledger, repo: Path, view: View, keys: set[Key]) -> tuple[dict[Key, int], dict[Key, int]]:
    history = view.history or History(repo)
    base = history.base or ""
    moved = history.moved
    left = set(moved.values()) - set(moved)
    old = {key: view.relocated.get(key, (key[0], moved.get(key[1], "" if key[1] in left else key[1]))) for key in keys}
    text = escape_scan.file_at(repo, base, ledger.record)
    if text is None and ledger.at_commit is None:
        return dict.fromkeys(old, _ADOPTED), {}
    count = ledger.at_commit
    held = recorded_counts(ledger.record, text) if text is not None or count is None else count(repo, base, {p for _, p in old.values()})
    adopted = setting_adoption(repo, base, text, set(old.values())) if ledger is SETTINGS else {}
    if ledger is PROGRAMS and (text is None or not held) and count is not None:
        adopted = dict(held) if text is None else dict(count(repo, base, {p for _, p in old.values()}))
    held.update(adopted)
    authored = set(code_files.authored([path for _, path in held], repo))
    held = {key: n for key, n in held.items() if key[1] in authored}
    free = ledger.unbounded(repo, base, held) if text is not None else lambda _key: False
    ceiling = {key: _UNBOUNDED if free(key) else held.get(was, 0) for key, was in old.items()}
    return ceiling, {key: adopted[was] for key, was in old.items() if was in adopted}


@dataclass(frozen=True)
class View:
    files: FileListing | None = None
    scope: Callable[[Key], bool] | None = None
    history: History | None = None
    relocated: Mapping[Key, Key] = field(default_factory=dict)

    def holds(self, key: Key) -> bool:
        return self.scope is None or self.scope(key)


def judge(repo: Path, today: date, ledger: Ledger = SILENCERS, view: View | None = None) -> Judged:
    view = view or View()
    found = ledger.measure(repo, view.files)
    granted = approvals.granted(repo, today)
    if ledger is SILENCERS:
        granted = dict(granted)
        for (rule, path), count in tuple(granted.items()):
            if rule.startswith("setting:hadolint.ignore="):
                granted[f"hadolint-ignore:{rule.partition('=')[2]}", path] = count
    path = repo / ledger.record
    written = recorded_counts(ledger.record, path.read_text(encoding="utf-8")) if path.is_file() else {}
    skipped = setting_scan.skipped(repo, view.files) if ledger is SETTINGS else {}
    written = {key: n for key, n in written.items() if not setting_scan.covered(key, skipped) or key in found}
    granted = {key: n for key, n in granted.items() if not setting_scan.covered(key, skipped) or key in found}
    history = view.history or History(repo)
    relocated = ledger.relocated(repo, history.base, history.moved) if history.base else {}
    free = ledger.exempt(repo, {*written, *granted, *relocated})
    free |= {old for new, old in relocated.items() if new in free}
    written = {key: n for key, n in written.items() if key not in free}
    debt = {key: n - granted.get(key, 0) for key, n in sorted(found.items()) if n > granted.get(key, 0)}
    unused = tuple(
        f"approval of {_pair_text(key)} grants {n}, the file holds {found[key]}: lower its count"
        for key, n in sorted(granted.items())
        if ledger.owns(key[0]) and key not in free and n > found[key] and view.holds(key) and not setting_scan.covered(key, skipped)
    )
    plain = Judged(debt, stale=unused, total=found.total(), recorded=path.is_file(), skipped=tuple(skipped.values()))
    if history.base is None:
        if not debt and not written:
            return plain
        return replace(plain, grown=("no base to compare with (no default branch or upstream): fetch it",))
    compared = _compare(
        repo,
        ledger,
        replace(view, history=history, relocated=relocated, scope=lambda key: view.holds(key) and not setting_scan.covered(key, skipped)),
        debt,
        written,
    )
    return replace(compared, stale=compared.stale + unused, total=plain.total, recorded=plain.recorded, skipped=plain.skipped)


def _compare(repo: Path, ledger: Ledger, view: View, debt: dict[Key, int], written: dict[Key, int]) -> Judged:
    history = view.history or History(repo)
    moved = history.moved
    new_of = {old: new for new, old in moved.items()}
    new_keys = {old: new for new, old in view.relocated.items()}
    record = {new_keys.get((rule, file), (rule, new_of.get(file, file))): n for (rule, file), n in written.items()}
    ceiling, adopting = _ceiling(ledger, repo, view, set(record) | set(debt))
    more = {k: n for k, n in debt.items() if n > record.get(k, 0)}
    added = tuple(f"{_pair_text(k)}: {n}, allowed {record.get(k, 0)}" for k, n in more.items())
    grown = tuple(f"{_pair_text(k)}: record {n}, the base allows {ceiling[k]}" for k, n in sorted(record.items()) if n > ceiling[k])
    over = tuple(f"{_pair_text(k)}: {n}, the base allows {ceiling[k]}" for k, n in more.items() if n > ceiling[k])
    stale = tuple(
        f"{_pair_text(k)}: record {n}, the file holds {debt.get(k, 0)}"
        for k, n in sorted(record.items())
        if n > debt.get(k, 0) and view.holds(k)
    )
    stale += tuple(f"{_pair_text(k)}: recorded under its old path" for k in sorted(set(written) - set(record)))
    new_rules = tuple(
        f"{_pair_text(k)}: {n}, allowed {record.get(k, 0)}" for k, n in more.items() if ceiling[k] == _UNBOUNDED or n <= adopting.get(k, 0)
    )
    return Judged(debt, added, grown or over, stale, new_rules)


def summary(lines: tuple[str, ...]) -> str:
    shown = "; ".join(lines[:_MORE])
    return shown + (f"; and {len(lines) - _MORE} more" if len(lines) > _MORE else "")


def lock(repo: Path, judged: Judged, ledger: Ledger = SILENCERS) -> bool:
    if judged.grown or (judged.recorded and set(judged.added) - set(judged.new_rules)):
        return False
    path = repo / ledger.record
    if not judged.debt and not judged.recorded and ledger is not SILENCERS:
        return True
    record = {f"{rule} {file}": n for (rule, file), n in judged.debt.items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return True


def lower(repo: Path, judged: Judged, ledger: Ledger) -> int:
    path = repo / ledger.record
    if not judged.recorded or judged.added or judged.grown:
        return 0
    written = recorded_counts(ledger.record, path.read_text(encoding="utf-8"))
    if written == judged.debt:
        return 0
    changed = sum(n != judged.debt.get(key) for key, n in written.items())
    return changed if lock(repo, judged, ledger) else 0


LEDGERS = (
    (SILENCERS, "silencers"),
    (CONSTRUCT_LEDGER, "counted constructs"),
    (SETTINGS, "ignores in tool settings"),
    (SOURCE_PATHS, "source paths hidden from linters"),
    (PROGRAMS, "files outside checked TypeScript programs"),
)


def command(repo: Path, today: date, *, lock_it: bool) -> tuple[int, list[str]]:
    code, lines = 0, list[str]()
    for ledger, what in LEDGERS:
        try:
            judged = judge(repo, today, ledger=ledger)
            lines.extend(f"escapes: {note}" for note in judged.skipped)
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
