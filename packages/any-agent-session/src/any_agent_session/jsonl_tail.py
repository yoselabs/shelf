"""The latest record of a JSON-lines file that satisfies a test, read from the file's end so a long transcript stays cheap."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

TAIL_BYTES = 1 << 20  # a title line is rewritten through the session, so the last MiB holds the current one


@dataclass(frozen=True)
class Found:
    """`value` is "" when nothing matched; `problem` says why the file could not be read ("" when it was)."""

    value: str = ""
    problem: str = ""


def latest(path: Path, marker: str, pick: Callable[[dict[str, object]], str]) -> Found:
    """`pick` of the last line containing `marker` whose `pick` is not empty. A missing file is no match, not a problem."""
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, 2)
            handle.seek(max(0, size - TAIL_BYTES))
            # lossy-ok: parse: a title is shown to a person, never stored; a torn first character must not lose the rest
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
            torn += 1  # the tail's first line is cut mid-record; a writer may be mid-line on the last
            continue
        value = pick(record) if isinstance(record, dict) else ""
        if value:
            return Found(value)
    return Found(problem=f"{path}: {torn} unreadable line(s)" if torn else "")
