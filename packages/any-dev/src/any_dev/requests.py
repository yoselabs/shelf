"""Asking a live supervisor to do something: a request file in, an answer file out, both written atomically."""

from __future__ import annotations

import json
import time
import uuid
from typing import TYPE_CHECKING

from atomic_io import atomic_write_json

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from any_dev.layout import Layout

_WAIT = 0.05


def submit(layout: Layout, action: str, service: str, *, timeout: float, supervised: Callable[[], bool]) -> dict[str, object]:
    """Ask the supervisor to ``action`` ``service`` and wait up to ``timeout`` seconds for its answer (``ok``, ``reason``).

    Gives up at once when ``supervised`` says the supervisor is gone: nobody is left to answer."""
    token = uuid.uuid4().hex
    atomic_write_json(layout.requests / f"{token}.req", {"action": action, "service": service}, fsync=False)
    answer = layout.requests / f"{token}.done"
    end = time.monotonic() + timeout
    while not answer.exists():
        if not supervised():
            layout.requests.joinpath(f"{token}.req").unlink(missing_ok=True)
            return {"ok": False, "reason": "the session ended before it answered"}
        if time.monotonic() >= end:
            layout.requests.joinpath(f"{token}.req").unlink(missing_ok=True)
            return {"ok": False, "reason": f"no answer from the session within {timeout:g} s"}
        time.sleep(_WAIT)
    result: dict[str, object] = json.loads(answer.read_text(encoding="utf-8"))
    answer.unlink()
    return result


def pending(layout: Layout) -> list[tuple[Path, dict[str, str]]]:
    """The request files waiting, oldest name first, each with its parsed body; the file is gone once returned."""
    found = []
    for path in sorted(layout.requests.glob("*.req")):
        body = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        found.append((path, body))
    return found


def answer(path: Path, result: dict[str, object]) -> None:
    """Write the answer next to a request (``<token>.req`` -> ``<token>.done``)."""
    atomic_write_json(path.with_suffix(".done"), result, fsync=False)
