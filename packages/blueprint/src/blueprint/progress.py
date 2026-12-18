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
def stage(name: str, sink: TextIO | None) -> Generator[None]:
    """Write `blueprint: <name> ...` on entry and `blueprint: <name> done <n>s` on exit (also when the stage raises)."""
    if sink is None:
        yield
        return
    sink.write(f"blueprint: {name} ...\n")
    sink.flush()
    started = time.monotonic()
    try:
        yield
    finally:
        sink.write(f"blueprint: {name} done {round(time.monotonic() - started)}s\n")
        sink.flush()
