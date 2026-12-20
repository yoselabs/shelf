"""The command line: every verb answers --help, a refused spec exits 1 before anything starts."""

from __future__ import annotations

import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.conftest import Dev  # pyrefly: ignore[missing-import]


@pytest.mark.parametrize(
    "command",
    [[], ["up"], ["stop"], ["restart"], ["status"], ["supervise"], ["watch"]],
)
def test_help_is_answered_and_changes_nothing(command: list[str]) -> None:
    result = subprocess.run([sys.executable, "-m", "any_dev", *command, "--help"], capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0
    assert "usage:" in result.stdout


def test_an_unknown_flag_is_refused() -> None:
    result = subprocess.run([sys.executable, "-m", "any_dev", "up", "--nope"], capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 2


def test_a_refused_spec_exits_1_and_starts_nothing(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    wt.write('[[service]]\nname = "web"\nready = "/"\ncommand = ["vite", "--host", "0.0.0.0", "--port", "{port}"]\n')
    result = wt.cli("up")
    assert result.returncode == 1
    assert "beyond 127.0.0.1" in result.stderr
    assert not (wt.root / ".cache").exists()
