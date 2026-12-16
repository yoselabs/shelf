"""A journal of finished stages: what a run did, kept so a killed run can be resumed and a stale one cannot write.

The protocol is store-neutral; :class:`MemoryJournal` is the reference adapter, :func:`check_journal` the contract any adapter passes.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from content_digest import digest

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

__all__ = ["Entry", "Fingerprint", "Journal", "MemoryJournal", "check_journal", "fingerprint"]


@dataclass(frozen=True, slots=True)
class Fingerprint:
    """What a stage result is valid for: the stage, its version, and a digest of its input. A changed one is never reused."""

    stage: str
    version: str
    input: str


@dataclass(frozen=True, slots=True)
class Entry:
    """One finished stage of one run. ``value`` is the stage's result as text (the caller chooses the encoding)."""

    run: str
    fingerprint: Fingerprint
    value: str
    at: float


class Journal(Protocol):
    """Where a run writes each finished stage and reads them back to resume.

    ``append`` takes ``guard``, a callable that raises when the writer's turn has passed (for example
    ``lambda: fence.check(claim)``). An adapter must call it inside the same atomic step as the write, so a writer that lost its
    turn writes nothing; whatever ``guard`` raises propagates unchanged. ``read`` returns a run's entries, oldest first.
    """

    async def append(self, entry: Entry, *, guard: Callable[[], None]) -> None: ...

    async def read(self, run: str) -> tuple[Entry, ...]: ...


def fingerprint(stage: str, version: str, value: object) -> Fingerprint:
    """The fingerprint of ``stage`` at ``version`` fed ``value`` (any JSON-able value; the digest is of its canonical JSON)."""
    return Fingerprint(stage, version, digest(value))


class MemoryJournal:
    """A journal in a dict: for tests and for runs that need no durability."""

    def __init__(self) -> None:
        self._entries: dict[str, list[Entry]] = {}

    async def append(self, entry: Entry, *, guard: Callable[[], None]) -> None:
        guard()
        self._entries.setdefault(entry.run, []).append(entry)

    async def read(self, run: str) -> tuple[Entry, ...]:
        return tuple(self._entries.get(run, ()))


async def check_journal(make: Callable[[], Awaitable[Journal]]) -> None:
    """Raise ``AssertionError`` unless ``make()`` returns a journal that keeps the contract; adapters call this in their tests."""
    journal = await make()
    first = Entry("r1", Fingerprint("plan", "1", "a"), "one", time.time())
    second = Entry("r1", Fingerprint("code", "1", "b"), "two", time.time())
    other = Entry("r2", Fingerprint("plan", "1", "a"), "x", time.time())
    _expect(ok=await journal.read("r1") == (), why="a run with no entries reads empty")
    for entry in (first, second, other):
        await journal.append(entry, guard=_allow)
    _expect(ok=await journal.read("r1") == (first, second), why="entries come back oldest first, per run")
    _expect(ok=await journal.read("r2") == (other,), why="another run's entries are separate")

    def refuse() -> None:
        why = "the writer's turn has passed"
        raise ValueError(why)

    refused = Entry("r1", Fingerprint("ship", "1", "c"), "late", time.time())
    raised: ValueError | None = None
    try:
        await journal.append(refused, guard=refuse)
    except ValueError as caught:
        raised = caught
    _expect(ok=raised is not None, why="append must propagate what guard raises")
    _expect(ok=await journal.read("r1") == (first, second), why="a refused append writes nothing")


def _allow() -> None:
    return None


def _expect(*, ok: bool, why: str) -> None:
    if not ok:
        raise AssertionError(why)
