from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

TAIL_BYTES = 1 << 20


@dataclass(frozen=True)
class Found:
    value: str = ""
    problem: str = ""


def latest(path: Path, marker: str, pick: Callable[[dict[str, object]], str]) -> Found:
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - TAIL_BYTES))
            # lossy-ok: parse
            text = handle.read().decode("utf-8", errors="replace")
    except FileNotFoundError:
        return Found()
    except OSError as error:
        return Found(problem=f"{path}: {error.strerror or error}")
    torn = 0
    for line in reversed(text.splitlines()):
        if marker not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            torn += 1
            continue
        value = pick(record) if isinstance(record, dict) else ""
        if value:
            return Found(value)
    return Found(problem=f"{path}: {torn} unreadable line(s)" if torn else "")
