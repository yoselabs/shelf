"""A test that runs an inner pytest through `pytester` runs it in a subprocess, never in-process.

In-process runs share the xdist worker's `sys.modules`: an inner test module whose basename matches a real test module already
imported in that worker fails collection with "import file mismatch" (2026-12-05: bdd-tags' inner `test_probe.py` against
process-lock's `tests/test_probe.py`, red only when xdist put both on one worker). `runpytest_subprocess` gives the inner run its own
interpreter; `runpytest` and `runpytest_inprocess` are refused. Each row of `_ALLOWED` is a file that runs in-process on purpose,
with the reason; a new one never joins.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest

_ROOT = Path(__file__).resolve().parent.parent
_IN_PROCESS = {"runpytest", "runpytest_inprocess", "inline_run"}
_ALLOWED = {
    # its inner modules take pytester's default name (the outer test's own, unique) and load the repo's `tools.test_budget` plugin,
    # which a subprocess run cannot import
    "tests/test_test_budget.py",
}


def _test_files() -> list[Path]:
    found = [*(_ROOT / "tests").rglob("*.py"), *(_ROOT / "packages").glob("*/tests/**/*.py")]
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
