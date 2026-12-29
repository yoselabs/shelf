from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner_python.graph import member_paths

if TYPE_CHECKING:
    import pytest

_ROOT = Path(__file__).resolve().parent.parent
_IN_PROCESS = {"runpytest", "runpytest_inprocess", "inline_run"}
_ALLOWED = {
    "tests/test_test_budget.py",
}


def _test_files() -> list[Path]:
    found = [
        *(_ROOT / "tests").rglob("*.py"),
        *(p for directory in member_paths(_ROOT).values() for p in (_ROOT / directory / "tests").rglob("*.py")),
    ]
    return [p for p in found if "__pycache__" not in p.parts and ".venv" not in p.parts]


def _in_process_calls(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        f"{path.relative_to(_ROOT)}:{node.lineno}: {node.func.attr}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in _IN_PROCESS
    ]


def test_no_test_runs_an_inner_pytest_in_process() -> None:
    hits = [hit for path in _test_files() if str(path.relative_to(_ROOT)) not in _ALLOWED for hit in _in_process_calls(path)]
    assert not hits, "run the inner pytest with pytester.runpytest_subprocess:\n" + "\n".join(hits)


def test_the_rule_sees_an_in_process_run_and_lets_a_subprocess_run_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", tmp_path)
    planted = tmp_path / "test_x.py"
    planted.write_text("def test_x(pytester):\n    pytester.runpytest('-q')\n    pytester.runpytest_subprocess('-q')\n", encoding="utf-8")
    assert _in_process_calls(planted) == ["test_x.py:2: runpytest"]


def test_every_allowed_row_still_runs_in_process() -> None:
    assert all(_in_process_calls(_ROOT / row) for row in _ALLOWED), "drop the row of a file that no longer runs in-process"
