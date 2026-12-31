from __future__ import annotations

import io
import os
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner import Receipts
from gate_runner.cli import main as gate_main
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_private_gate_history")

RAN = "from pathlib import Path\ndef test_once():\n    Path('ran').write_text('x')\n"


def _gate(root: Path, *pytest_args: str) -> list[str]:
    args = ["test", "--cwd", str(root), "--receipts", str(root / "receipts.json"), "--", sys.executable, "-m", "gate_runner_python", "run"]
    return [*args, "--workers", "1", *([f"--pytest-args={' '.join(pytest_args)}"] if pytest_args else [])]


@pytest.mark.parametrize("how", ["--collect-only", "--co", "addopts"])
def test_a_collect_only_run_passes_records_nothing_and_a_normal_run_still_runs(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    root = project(once=RAN)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    if how == "addopts":
        (root / "pytest.ini").write_text("[pytest]\naddopts = --co\n")
    stdin = io.StringIO("test_once.py\tonce\n")
    assert gate_main(_gate(root, *([] if how == "addopts" else [how])), stdin=stdin) == 0
    assert "no test ran (collect-only), nothing recorded" in "".join(capsys.readouterr())
    assert not Receipts(root / "receipts.json").has("test_once.py", "once")
    assert not (root / "ran").exists()
    (root / "pytest.ini").write_text("[pytest]\n")
    assert gate_main(_gate(root), stdin=io.StringIO("test_once.py\tonce\n")) == 0
    assert (root / "ran").exists()
    assert Receipts(root / "receipts.json").has("test_once.py", "once")


def test_a_collection_error_fails_even_when_only_collecting(project: Callable[..., Path]) -> None:
    root = project(broken="def test_x(:\n")
    result = run_tests(["test_broken.py"], cwd=root, env=os.environ, extra=("--collect-only",))
    assert not result.ok
    assert result.passed == ()


def test_selected_tests_that_never_ran_still_fail_and_name_the_suite_and_the_count(
    project: Callable[..., Path], capsys: pytest.CaptureFixture[str]
) -> None:
    root = project(cut="def test_a():\n    pass\n\ndef test_b():\n    pass\n")
    (root / "conftest.py").write_text("def pytest_runtestloop(session):\n    return True\n")
    result = run_tests(["test_cut.py"], cwd=root, env=os.environ)
    assert not result.ok
    assert result.passed == ()
    assert "test_cut.py: 2 selected test(s) never ran; no suite receipt recorded" in capsys.readouterr().err
