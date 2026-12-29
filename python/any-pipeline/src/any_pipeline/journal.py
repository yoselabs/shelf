from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, Protocol

from content_digest import digest

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

__all__ = [
    "Entry",
    "Fingerprint",
    "Journal",
    "MemoryJournal",
    "Standing",
    "begin",
    "check_journal",
    "fingerprint",
    "next_visit",
    "settle",
    "standing",
    "to_record",
]

type State = Literal["intent", "done"]


@dataclass(frozen=True, slots=True)
class Fingerprint:
    stage: str
    version: str
    input: str
    visit: int = 1


@dataclass(frozen=True, slots=True)
class Entry:
    run: str
    fingerprint: Fingerprint
    value: str
    at: float
    state: State = "done"
    seq: int = field(default=0, compare=False)


@dataclass(frozen=True, slots=True)
class Standing:
    state: Literal["absent", "unknown", "done"]
    visit: int


class Journal(Protocol):
    async def append(self, entry: Entry, *, guard: Callable[[], None]) -> None: ...

    async def read(self, run: str) -> tuple[Entry, ...]: ...


def fingerprint(stage: str, version: str, value: object, visit: int = 1) -> Fingerprint:
    return Fingerprint(stage, version, digest(value), visit)


async def begin(journal: Journal, run: str, fp: Fingerprint, *, guard: Callable[[], None]) -> None:
    await journal.append(Entry(run, fp, "", time.time(), "intent"), guard=guard)


async def settle(journal: Journal, run: str, fp: Fingerprint, value: str, *, guard: Callable[[], None]) -> None:
    await journal.append(Entry(run, fp, value, time.time(), "done"), guard=guard)


def standing(entries: tuple[Entry, ...], fp: Fingerprint) -> Standing:
    same = [e for e in entries if _same_work(e.fingerprint, fp)]
    if not same:
        return Standing("absent", 0)
    last = max(e.fingerprint.visit for e in same)
    latest = [e for e in same if e.fingerprint.visit == last]
    return Standing("done" if any(e.state == "done" for e in latest) else "unknown", last)


def next_visit(entries: tuple[Entry, ...], fp: Fingerprint) -> int:
    return standing(entries, fp).visit + 1


def to_record(entry: Entry) -> dict[str, object]:
    fp = entry.fingerprint
    return {
        "seq": entry.seq,
        "run": entry.run,
        "stage": fp.stage,
        "version": fp.version,
        "input": fp.input,
        "visit": fp.visit,
        "state": entry.state,
        "value": entry.value,
        "at": entry.at,
    }


def _same_work(a: Fingerprint, b: Fingerprint) -> bool:
    return (a.stage, a.version, a.input) == (b.stage, b.version, b.input)


class MemoryJournal:
    def __init__(self) -> None:
        self._entries: dict[str, list[Entry]] = {}
        self._seq = 0

    async def append(self, entry: Entry, *, guard: Callable[[], None]) -> None:
        guard()
        self._seq += 1
        self._entries.setdefault(entry.run, []).append(replace(entry, seq=self._seq))

    async def read(self, run: str) -> tuple[Entry, ...]:
        return tuple(self._entries.get(run, ()))


async def check_journal(make: Callable[[], Awaitable[Journal]]) -> None:
    journal = await make()
    first = Entry("r1", Fingerprint("plan", "1", "a"), "one", time.time())
    second = Entry("r1", Fingerprint("code", "1", "b"), "two", time.time())
    other = Entry("r2", Fingerprint("plan", "1", "a"), "x", time.time())
    _expect(ok=await journal.read("r1") == (), why="a run with no entries reads empty")
    for entry in (first, second, other):
        await journal.append(entry, guard=_allow)
    _expect(ok=await journal.read("r1") == (first, second), why="entries come back oldest first, per run")
    _expect(ok=await journal.read("r2") == (other,), why="another run's entries are separate")
    seqs = [e.seq for e in await journal.read("r1")]
    _expect(ok=seqs[0] < seqs[1], why="entries carry a sequence number that increases with every append")
    redo = Entry("r1", Fingerprint("plan", "1", "a", 2), "", time.time(), "intent")
    await journal.append(redo, guard=_allow)
    _expect(ok=(await journal.read("r1"))[-1] == redo, why="visit and state survive the round trip")
    _expect(ok=(await journal.read("r1"))[0] == first, why="a default entry reads back as visit 1, done")
    await journal.append(Entry("r1", Fingerprint("plan", "1", "a", 2), "ok", time.time()), guard=_allow)
    _expect(ok=(await journal.read("r1"))[-2].state == "intent", why="an intent and its settlement are two entries")

    def refuse() -> None:
        why = "the writer's turn has passed"
        raise ValueError(why)

    before = len(await journal.read("r1"))
    refused = Entry("r1", Fingerprint("ship", "1", "c"), "late", time.time())
    raised: ValueError | None = None
    try:
        await journal.append(refused, guard=refuse)
    except ValueError as caught:
        raised = caught
    _expect(ok=raised is not None, why="append must propagate what guard raises")
    _expect(ok=len(await journal.read("r1")) == before, why="a refused append writes nothing")


def _allow() -> None:
    return None


def _expect(*, ok: bool, why: str) -> None:
    if not ok:
        raise AssertionError(why)
