from __future__ import annotations

import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, TextIO

if TYPE_CHECKING:
    from collections.abc import Generator


@contextmanager
def stage(name: str, sink: TextIO | None, ledger: dict[str, float] | None = None) -> Generator[None]:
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
    return ", ".join(f"{name} {round(seconds)}s" for name, seconds in ledger.items())
