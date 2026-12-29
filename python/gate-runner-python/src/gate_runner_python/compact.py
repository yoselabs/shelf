from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

_HEADER = re.compile(r"^=+ (?P<name>.+?) =+\s*$")
_HIDDEN = ("FAILURES", "ERRORS", "warnings summary")
_OUTCOME = re.compile(r"^(?:FAILED|ERROR) ")
SHOW_BELOW = 4
MAX_LINE = 220
MAX_DETAIL = 150
FIRST_FAILURE = 15


class Compact:
    def __init__(self, write: Callable[[str], None], log: Path) -> None:
        self._write = write
        self._part = log.with_name(f"{log.name}.{os.getpid()}.part")
        self._log = self._part.open("w", encoding="utf-8")
        self.log_path = log
        self._hiding = False
        self._held: list[str] = []
        self._hidden_lines = 0
        self._failures = 0

    def feed(self, line: str) -> None:
        self._log.write(line)
        if line.startswith("gate-runner-python: stopped early"):
            self._hiding = False
        header = _HEADER.match(line)
        if header:
            self._hiding = header.group("name") in _HIDDEN
        if self._hiding:
            self._hidden_lines += 1
            if len(self._held) < 4 * MAX_DETAIL:
                self._held.append(line)
            return
        if _OUTCOME.match(line):
            self._failures += 1
            if len(line) > MAX_LINE:
                line = line[: MAX_LINE - 1] + "…\n"
        self._write(line)

    def finish(self) -> None:
        self._log.close()
        if self._failures or self._hidden_lines:
            self._part.replace(self.log_path)
        else:
            self._part.unlink(missing_ok=True)
        if not self._hidden_lines:
            return
        if 0 < self._failures <= SHOW_BELOW:
            self._write("".join(self._held[:MAX_DETAIL]))
            return
        self._write(self._first_failure())
        self._write(
            f"gate-runner-python: {self._hidden_lines} lines of tracebacks and warnings held back; "
            f"full output: {self.log_path} (GATE_RUNNER_FULL=1 prints it all)\n"
        )

    def _first_failure(self) -> str:
        block: list[str] = []
        for line in self._held:
            if line.startswith("_") and block:
                break
            if not _HEADER.match(line) and (block or line.startswith("_")):
                block.append(line)
        return "".join(block[:FIRST_FAILURE])
