"""The checker rejects an undeclared effect, a wrong response type and an un-timed process."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_ROWS = Path(__file__).with_name("rows.py")
_PINNED = re.compile(r"\s*# pyrefly: ignore\[[a-z-]+\]")


def test_the_checker_rejects_every_planted_violation(tmp_path: Path) -> None:
    source = _ROWS.read_text(encoding="utf-8")
    planted = len(_PINNED.findall(source))
    stripped = tmp_path / "rows_open.py"  # outside the tree: a scratch file in it is seen by every scan that runs beside this test
    stripped.write_text(_PINNED.sub("", source), encoding="utf-8")
    done = _check(stripped)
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


def _repo_config() -> Path:
    """The repo's own pyrefly config, so the copy is judged by the rules the gate uses (a copy of it would drift).

    Asked of git, not climbed to from this file: `pyproject.toml` is deliberately mapped to no package (every suite runs when it changes).
    """
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=_ROWS.parent, capture_output=True, text=True, timeout=30, check=True
    ).stdout.strip()
    return Path(top) / "pyproject.toml"


def _check(stripped: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pyrefly", "check", "--config", str(_repo_config()), str(stripped)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=stripped.parent,
    )
