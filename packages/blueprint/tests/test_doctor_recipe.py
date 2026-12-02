"""`just doctor` (shelf-49i): the pinned tools' versions, one line per missing piece, exit 1 when any is missing."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")


def _doctor(tmp_path: Path, *, missing: str) -> subprocess.CompletedProcess[str]:
    """Run the rendered `doctor` recipe with a stand-in `mise` that lists one tool and `missing` as not installed."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    mise = bin_dir / "mise"
    script = f'#!/bin/sh\nif [ "$2" = "--missing" ]; then printf "%s" "{missing}"; else echo "uv 0.13.0 pinned"; fi\n'
    mise.write_text(script, encoding="utf-8")
    mise.chmod(mise.stat().st_mode | stat.S_IEXEC)
    justfile = tmp_path / "justfile"
    justfile.write_text(render.parts(tmp_path)[".config/blueprint/base.just"], encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    return subprocess.run(["just", "--justfile", str(justfile), "doctor"], capture_output=True, text=True, env=env, check=False)


def test_doctor_lists_the_pinned_tools_and_passes_when_none_is_missing(tmp_path: Path) -> None:
    done = _doctor(tmp_path, missing="")
    assert done.returncode == 0, done.stderr
    assert "uv 0.13.0" in done.stdout


def test_doctor_names_a_missing_pinned_tool_and_exits_one(tmp_path: Path) -> None:
    done = _doctor(tmp_path, missing="gitleaks  8.30.1  missing")
    assert done.returncode == 1
    assert "missing pinned tools (run just tools):" in done.stdout
    assert "gitleaks" in done.stdout
