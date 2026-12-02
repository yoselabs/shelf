"""CLI: `rank` prints a Markdown table; `change --strict` exits 1 on a gate flag."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from test_lineage.cli import main

if TYPE_CHECKING:
    from pathlib import Path


def test_rank_prints_the_table(shop: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rank", str(shop)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("# Test lineage")
    assert "| 1 | `src/shop/orders.py:1 place` | 2 |" in out


def test_change_and_gate_report_a_grown_function(shop: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def git(*a: str) -> None:
        subprocess.run(["git", "-C", str(shop), "-c", "user.email=a@b", "-c", "user.name=n", *a], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "base")
    assert main(["change", str(shop), "--base", "HEAD"]) == 0
    assert "0 changed functions" in capsys.readouterr().out
    body = "".join(f"    if order == {i}:\n        return {i}\n" for i in range(12))
    (shop / "src/shop/reports.py").write_text("def make_summary(order):\n" + body + "    return 0\n", encoding="utf-8")
    assert main(["gate", str(shop), "--base", "HEAD"]) == 1
    assert "FLAG" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--help"], ["rank", "--help"], ["change", "--help"], ["gate", "--help"]])
def test_help_answers_and_changes_nothing(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main(argv)
    assert e.value.code == 0
    assert "usage" in capsys.readouterr().out.lower()
