"""The real interpreter, on real files, locks and processes."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_plan import Acquire, EffectFailedError, Program, Read, Release, Run, Unlink, do, run
from any_plan.pilot_mailbox import post, take

if TYPE_CHECKING:
    from pathlib import Path


def test_post_then_take_on_a_real_mailbox(tmp_path: Path) -> None:
    box, lock = tmp_path / "box", tmp_path / "box.lock"
    assert run(post(box, lock, lambda old: (old or b"") + b"hi")) is True
    assert box.read_bytes() == b"hi"
    assert run(take(box, lock)) == b"hi"
    assert not box.exists()
    assert run(take(box, lock)) is None


def test_a_failed_effect_is_thrown_into_the_program(tmp_path: Path) -> None:
    def prog() -> Program[Read, None]:
        yield from do(Read(tmp_path))  # a directory: not a file

    with pytest.raises(EffectFailedError):
        run(prog())


def test_run_effect_returns_the_exit_code_and_times_out() -> None:
    def prog() -> Program[Run, tuple[int, int]]:
        ok = yield from do(Run(("true",), 10.0))
        slow = yield from do(Run(("sleep", "5"), 0.2))
        return ok, slow

    assert run(prog()) == (0, 124)


def test_a_lock_the_program_forgot_is_released_and_reported(tmp_path: Path) -> None:
    lock = tmp_path / "l"

    def leaky() -> Program[Acquire | Read, None]:
        yield Acquire(lock, 1.0)
        yield from do(Read(tmp_path / "nope"))

    with pytest.raises(RuntimeError, match="still held"):
        run(leaky())

    def second() -> Program[Acquire | Release | Unlink, None]:
        yield Acquire(lock, 0.1)
        yield Release(lock)
        yield from do(Unlink(tmp_path / "nope"))

    run(second())  # the leaked lock was released, so this takes it
