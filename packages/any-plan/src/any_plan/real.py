"""The real interpreter: each effect runs through the shelf package that owns that danger.

``Read``/``Write``/``Unlink`` are plain and atomic file calls (atomic-io), ``Acquire``/``Release`` are process-lock,
``Run`` is stream-proc's ``capture`` (the child leads a session of its own and the whole tree is stopped on a timeout).
An effect that fails is thrown into the program as :class:`EffectFailedError`. Programs are synchronous generators.
"""

from __future__ import annotations

import contextlib
import time
from typing import TYPE_CHECKING, assert_never

from atomic_io import atomic_write_bytes
from process_lock import LockHeldError, ProcessLock
from stream_proc import capture

from any_plan.effects import Acquire, EffectFailedError, Read, Release, Run, Sleep, Unlink, Write

if TYPE_CHECKING:
    from pathlib import Path

    from any_plan.effects import Effect, Program

__all__ = ["run"]


def _perform_effect(effect: Effect, locks: dict[Path, ProcessLock]) -> object:
    match effect:
        case Read(path):
            try:
                return path.read_bytes()
            except FileNotFoundError:
                return None
        case Write(path, data):
            atomic_write_bytes(path, data, fsync=False)
        case Unlink(path):
            path.unlink(missing_ok=True)
        case Acquire(path, timeout):
            locks[path] = ProcessLock.acquire_exclusive(path, timeout=timeout, label="any-plan")
        case Release(path):
            locks.pop(path).release()
        case Run(argv, timeout):
            return capture(argv, timeout=timeout).exit
        case Sleep(seconds):
            time.sleep(seconds)
        case _:
            assert_never(effect)
    return None


def run[R](program: Program[Effect, R]) -> R:
    """Run ``program`` to its end, performing each effect for real; a lock it still holds at the end is released and reported."""
    locks: dict[Path, ProcessLock] = {}
    try:
        result = _run_program(program, locks)
        if locks:
            msg = f"the program ended with a lock still held: {sorted(str(p) for p in locks)}"
            raise RuntimeError(msg)
        return result
    finally:
        with contextlib.suppress(RuntimeError):  # an unfinished program's `finally` may yield a Release; the locks are released below
            program.close()
        for lock in locks.values():
            lock.release()


def _run_program[R](program: Program[Effect, R], locks: dict[Path, ProcessLock]) -> R:
    try:
        pending = next(program)
        while True:
            try:
                response = _perform_effect(pending, locks)
            except (OSError, LockHeldError, KeyError) as error:
                failure = EffectFailedError(pending)
                failure.__cause__ = error  # the OS error stays in the traceback
                pending = program.throw(failure)
                continue
            pending = program.send(response)
    except StopIteration as stop:
        result: R = stop.value
        return result
