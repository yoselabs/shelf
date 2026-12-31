from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

from any_slot.__main__ import main

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    import pytest


def test_help_lists_every_operator_verb() -> None:
    out = subprocess.run((sys.executable, "-m", "any_slot", "--help"), check=True, capture_output=True, text=True).stdout
    for verb in ("list", "create", "check", "shell", "save", "discard", "saved", "drop-saved", "retire", "probe", "doctor"):
        assert verb in out


def test_create_then_list_shows_a_ready_slot(repo: Path, env: Mapping[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    ok = f"{sys.executable} -c pass"
    base = ["--repo", str(repo), "--ready", ok, "--prepare", ok, "--min-free-gb", "0"]
    assert main([*base, "create", "1"], env) == 0
    capsys.readouterr()
    assert main([*base, "list"], env) == 0
    assert "slot-1" in capsys.readouterr().out


def test_a_refusal_is_reported_and_exits_non_zero(repo: Path, env: Mapping[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--repo", str(repo), "retire", "slot-9"], env) == 1
    assert "slot-9 does not exist" in capsys.readouterr().err
