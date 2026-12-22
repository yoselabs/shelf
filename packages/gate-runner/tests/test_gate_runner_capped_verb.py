"""`python -m gate_runner capped --max-rss-mb N -- CMD...`: a command whose process tree is stopped when its resident set passes the cap."""

from __future__ import annotations

import sys

import pytest
from gate_runner.cli import main

PY = sys.executable
HOG = "import time\nb = bytearray(150 * 1024 * 1024)\nb[::4096] = b'x' * len(b[::4096])\ntime.sleep(60)\n"


def test_a_command_under_the_cap_passes_with_its_output_and_exit_code(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["capped", "--max-rss-mb", "4096", "--", PY, "-c", "print('hi')"]) == 0
    assert "hi" in capsys.readouterr().out


def test_its_own_exit_code_is_the_step_s(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["capped", "--max-rss-mb", "4096", "--", PY, "-c", "raise SystemExit(3)"]) == 3
    capsys.readouterr()


def test_a_tree_over_the_cap_is_stopped_and_named(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["capped", "--max-rss-mb", "50", "--", PY, "-c", HOG]) == 1
    assert "over max-rss-mb = 50" in capsys.readouterr().err


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["capped", "--max-rss-mb", "50"])
    assert stop.value.code == 2
    capsys.readouterr()
