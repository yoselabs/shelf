"""any-mailbox's ``take`` and ``post`` written as programs, with the mutants an explicit acquire/release invites.

The real code (``packages/any-mailbox``) holds its lock with ``with``; a program cannot, because it yields the
acquire and the release as data, so the guarantee ``with`` gave for free is written by hand here. That is the pilot's
question: does the model interpreter see the difference between the guarded program and a careless one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from any_plan import Acquire, Program, Read, Release, Unlink, Write, do, locked

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

LOCK_SECONDS = 30.0


def take(path: Path, lock: Path) -> Program[Acquire | Read | Unlink | Release, bytes | None]:
    """``Mailbox.take``: the waiting message, removed under the lock; ``None`` when empty."""
    if (yield from do(Read(path))) is None:  # the real code asks ``path.exists()`` here, outside the lock
        return None

    def under_lock() -> Program[Read | Unlink, bytes | None]:
        got = yield from do(Read(path))
        yield from do(Unlink(path))
        return got

    return (yield from locked(lock, LOCK_SECONDS, under_lock))


def take_leaks_on_failure(path: Path, lock: Path) -> Program[Acquire | Read | Unlink | Release, bytes | None]:
    """Mutant: raw acquire and release, the release on the happy path only; a failed read or unlink leaves the lock held."""
    yield Acquire(lock, LOCK_SECONDS)  # a raw yield: only ``locked`` is a door with a release in it
    got = yield from do(Read(path))
    yield from do(Unlink(path))
    yield Release(lock)
    return got


def take_unlocked(path: Path, _lock: Path) -> Program[Acquire | Read | Unlink | Release, bytes | None]:
    """Mutant: no lock at all, so two takers can both read the message and both remove it."""
    got = yield from do(Read(path))
    yield from do(Unlink(path))
    return got


def post(path: Path, lock: Path, update: Callable[[bytes | None], bytes | None]) -> Program[Acquire | Read | Write | Release, bool]:
    """``Mailbox.post``: replace the waiting message with ``update(waiting)`` under the lock."""

    def under_lock() -> Program[Read | Write, bool]:
        new = update((yield from do(Read(path))))
        if new is None:
            return False
        yield from do(Write(path, new))
        return True

    return (yield from locked(lock, LOCK_SECONDS, under_lock))
