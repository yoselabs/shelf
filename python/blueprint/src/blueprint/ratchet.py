from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

import stream_proc

from blueprint.config import RatchetEntry

if TYPE_CHECKING:
    from pathlib import Path

RECORD = ".config/ratchets.json"
_TIMEOUT = 600.0

Value = int | dict[str, int]


class Unreadable:
    def __init__(self, why: str) -> None:
        self.why = why


Runner = Callable[[tuple[str, ...]], str | Unreadable]


def spawn(repo: Path, env: dict[str, str]) -> Runner:

    def run(argv: tuple[str, ...]) -> str | Unreadable:
        try:
            done = stream_proc.completed(  # lossy-ok: display
                argv, cwd=repo, env=env, capture_output=True, text=True, errors="replace", timeout=_TIMEOUT, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return Unreadable(f"did not run ({type(exc).__name__})")
        return done.stdout

    return run


def _count(value: object) -> int | None:
    if isinstance(value, list):
        return len(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse(output: str) -> Value | Unreadable:
    try:
        data = json.loads(output)
    except ValueError as exc:
        return Unreadable(f"printed no JSON ({exc})")
    if isinstance(data, dict):
        counts = {str(k): _count(v) for k, v in data.items()}
        picked = {k: n for k, n in counts.items() if n is not None}
        return picked if len(picked) == len(counts) else Unreadable("printed an object with a value that is no number or list")
    count = _count(data)
    return Unreadable("did not print a number, a list or an object of those") if count is None else count


def load(repo: Path) -> dict[str, Value] | Unreadable:
    path = repo / RECORD
    return read_record(path.read_text(encoding="utf-8") if path.is_file() else None)


def read_record(text: str | None) -> dict[str, Value] | Unreadable:
    if text is None:
        return {}
    try:
        data = json.loads(text)
    except ValueError as exc:
        return Unreadable(str(exc))
    if not isinstance(data, dict) or any(parse(json.dumps(v)) != v for v in data.values()):
        return Unreadable("not a JSON object of numbers or of numbers by key")
    return {str(k): v for k, v in data.items()}


def grown_keys(old: dict[str, int], new: dict[str, int]) -> dict[str, int]:
    return {key: old.get(key, 0) for key, n in sorted(new.items()) if n > old.get(key, 0)}


def _growth(name: str, old: Value, new: Value) -> list[str]:
    if isinstance(old, int) and isinstance(new, int):
        return [f"{name} ({RECORD}): {new} > {old} (+{new - old})"] if new > old else []
    if isinstance(old, dict) and isinstance(new, dict):
        return [f"{name}[{key}] ({RECORD}): {new[key]} > {was} (+{new[key] - was})" for key, was in grown_keys(old, new).items()]
    return [f"{name}: the measure changed shape (a number became keys or the reverse); re-baseline by deleting its entry in {RECORD}"]


def _lowered(old: Value, new: Value) -> Value:
    if isinstance(old, int) and isinstance(new, int):
        return min(old, new)
    if isinstance(old, dict) and isinstance(new, dict):
        merged = {k: min(n, old[k]) for k, n in new.items() if k in old}
        return {k: n for k, n in merged.items() if n > 0}
    return new


class Judged:
    def __init__(self) -> None:
        self.problems: list[str] = []
        self.unrecorded: list[str] = []
        self.measured: dict[str, Value] = {}
        self.lowerable: list[str] = []


def judge(repo: Path, entries: tuple[RatchetEntry, ...], run: Runner) -> Judged:
    found = Judged()
    record = load(repo)
    if isinstance(record, Unreadable):
        found.problems.append(f"{RECORD} is not a JSON object of numbers or of numbers by key ({record.why})")
        return found
    for entry in entries:
        out = run(entry.command) if entry.command else Unreadable("is empty")
        value = parse(out) if isinstance(out, str) else out
        if isinstance(value, Unreadable):
            found.problems.append(f"{entry.name}: command {' '.join(entry.command) or '(none)'} {value.why}")
            continue
        found.measured[entry.name] = value
        if entry.name not in record:
            found.unrecorded.append(entry.name)
        elif grown := _growth(entry.name, record[entry.name], value):
            found.problems += grown
        elif _lowered(record[entry.name], value) != record[entry.name]:
            found.lowerable.append(entry.name)
    return found


def lock(repo: Path, entries: tuple[RatchetEntry, ...], found: Judged) -> list[str]:
    loaded = load(repo)
    record = loaded if isinstance(loaded, dict) else {}
    names = {e.name for e in entries}
    changes = [f"{n}: baseline {json.dumps(found.measured[n])}" for n in found.unrecorded]
    changes += [f"{n}: {json.dumps(record[n])} -> {json.dumps(_lowered(record[n], found.measured[n]))}" for n in found.lowerable]
    changes += [f"{n}: dropped (no longer declared)" for n in sorted(record.keys() - names)]
    if found.problems or not changes:
        return []
    new = {n: _lowered(record[n], v) if n in record else v for n, v in sorted(found.measured.items())}
    (repo / RECORD).parent.mkdir(parents=True, exist_ok=True)
    (repo / RECORD).write_text(json.dumps(new, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return changes


_OWN = "(measured by blueprint)"


def _with_own(run: Runner, own: Mapping[str, Value]) -> Runner:

    def answer(argv: tuple[str, ...]) -> str | Unreadable:
        return json.dumps(own[argv[1]]) if len(argv) == 2 and argv[0] == _OWN else run(argv)

    return answer


def command(
    repo: Path, entries: tuple[RatchetEntry, ...], env: dict[str, str], *, lock_it: bool, own: Mapping[str, Value] | None = None
) -> tuple[int, list[str]]:
    own = own or {}
    entries = (*entries, *(RatchetEntry(name, (_OWN, name)) for name in sorted(own)))
    if not entries:
        return 0, ["ratchet: no [[ratchet]] declared"]
    found = judge(repo, entries, _with_own(spawn(repo, env), own))
    if found.problems:
        return 1, [f"ratchet: {p}" for p in found.problems]
    if lock_it:
        changes = lock(repo, entries, found)
        return 0, [f"ratchet: {c}" for c in changes] or ["ratchet: nothing to lower"]
    if unrecorded := [n for n in found.unrecorded if n not in own]:
        return 1, [f"ratchet: {n}: not recorded; `blueprint gate ratchet --lock` writes the baseline" for n in unrecorded]
    return 0, [f"ratchet: {len(entries)} held" + (f"; {', '.join(found.lowerable)} can be locked lower" if found.lowerable else "")]
