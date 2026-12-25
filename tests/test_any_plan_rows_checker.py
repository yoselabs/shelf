from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_ROWS = _ROOT / "packages/any-plan/tests/rows.py"
_PINNED = re.compile(r"\s*# pyrefly: ignore\[[a-z-]+\]")


def test_the_checker_rejects_every_planted_violation(tmp_path: Path) -> None:
    source = _ROWS.read_text(encoding="utf-8")
    planted = len(_PINNED.findall(source))
    stripped = tmp_path / "rows_open.py"
    stripped.write_text(_PINNED.sub("", source), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pyrefly", "check", "--config", str(_ROOT / "pyproject.toml"), str(stripped)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        cwd=tmp_path,
    )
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
