"""One stage line on stderr when a long step starts and when it ends, so a run of minutes is never silent.

A sink of None is silent: `--json` output stays machine-clean.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from collections.abc import Generator


@contextmanager
def stage(name: str, sink: TextIO | None, ledger: dict[str, float] | None = None) -> Generator[None]:
    """Write `blueprint: <name> ...` on entry and `blueprint: <name> done <n>s` on exit (also when the stage raises).

    `ledger` takes the stage's seconds under its name, sink or not, so a run can tell what each stage cost.
    """
    started = time.monotonic()
    if sink is not None:
        sink.write(f"blueprint: {name} ...\n")
        sink.flush()
    try:
        yield
    finally:
        elapsed = time.monotonic() - started
        if ledger is not None:
            ledger[name] = ledger.get(name, 0.0) + elapsed
        if sink is not None:
            sink.write(f"blueprint: {name} done {round(elapsed)}s\n")
            sink.flush()


def spent(ledger: dict[str, float]) -> str:
    """`audit 12s, plan 3s, ...` in the order the stages ran."""
    return ", ".join(f"{name} {round(seconds)}s" for name, seconds in ledger.items())
