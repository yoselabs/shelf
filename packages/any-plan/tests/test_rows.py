"""The checker rejects an undeclared effect, a wrong response type and an un-timed process."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

_ROWS = Path(__file__).with_name("rows.py")
_PINNED = re.compile(r"\s*# pyrefly: ignore\[[a-z-]+\]")


def test_the_checker_rejects_every_planted_violation() -> None:
    source = _ROWS.read_text(encoding="utf-8")
    planted = len(_PINNED.findall(source))
    stripped = _ROWS.with_name(
        f"rows_open_{os.getpid()}.py"
    )  # beside the original: pyrefly finds the repo's config from the file's own directory
    stripped.write_text(_PINNED.sub("", source), encoding="utf-8")
    try:
        done = _check(stripped)
    finally:
        stripped.unlink()
    errors = re.findall(r"ERROR .*\[([a-z-]+)\]", done.stdout + done.stderr)
    assert planted == 7
    assert sorted(errors) == [
        "bad-argument-type",
        "bad-return",
        "bad-return",
        "invalid-yield",
        "invalid-yield",
        "invalid-yield",
        "missing-argument",
    ], done.stdout + done.stderr


def _check(stripped: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pyrefly", "check", str(stripped)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=_ROWS.parent,
    )
