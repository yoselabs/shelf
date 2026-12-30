from __future__ import annotations

import io
import os
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner import Receipts
from gate_runner.cli import main as gate_main
from gate_runner_python.cli import main
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_private_gate_history", "_selection_process_environment")


@pytest.fixture
def _selection_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "xdist.plugin")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)


@pytest.mark.parametrize("workers", [1, 2])
@pytest.mark.parametrize("filtering", ["addopts", "environment", "hook", "late-hook"])
def test_test_files_with_zero_selected_tests_fail_without_receipts(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], filtering: str, workers: int
) -> None:
    root = project(broken="def test_broken():\n    assert False\n")
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    if filtering == "addopts":
        (root / "pytest.ini").write_text("[pytest]\naddopts = -k no_such_test\n")
    elif filtering == "environment":
        monkeypatch.setenv("PYTEST_ADDOPTS", "-k no_such_test")
    else:
        decorator = "@pytest.hookimpl(wrapper=True, tryfirst=True)\n" if filtering == "late-hook" else ""
        after = "    yield\n" if filtering == "late-hook" else ""
        (root / "conftest.py").write_text(
            f"import pytest\n{decorator}def pytest_collection_modifyitems(items):\n{after}    items.clear()\n"
        )
    receipts = root / "receipts.json"
    args = [
        "test",
        "--cwd",
        str(root),
        "--receipts",
        str(receipts),
        "--",
        sys.executable,
        "-m",
        "gate_runner_python",
        "run",
        "--workers",
        str(workers),
    ]
    if workers > 1:
        args.append(f"--pytest-args=-n {workers}")
    assert gate_main(args, stdin=io.StringIO("test_broken.py\tbroken\n")) == 1
    assert not Receipts(receipts).has("test_broken.py", "broken")
    captured = capsys.readouterr()
    assert "test files but selected zero tests" in captured.out + captured.err


def test_unchanged_receipted_suites_do_not_need_another_test_run(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(once="from pathlib import Path\ndef test_once():\n    assert not Path('ran').exists()\n    Path('ran').touch()\n")
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    receipts = root / "receipts.json"
    args = [
        "test",
        "--cwd",
        str(root),
        "--receipts",
        str(receipts),
        "--",
        sys.executable,
        "-m",
        "gate_runner_python",
        "run",
        "--workers",
        "1",
    ]
    for _ in range(2):
        assert gate_main(args, stdin=io.StringIO("test_once.py\tonce\n")) == 0
    assert Receipts(receipts).has("test_once.py", "once")


def test_a_passing_suite_cannot_hide_another_empty_suite(project: Callable[..., Path]) -> None:
    root = project(ok="def test_ok():\n    pass\n", broken="def test_broken():\n    assert False\n")
    (root / "pytest.ini").write_text("[pytest]\naddopts = -k test_ok\n")
    result = run_tests(["test_ok.py", "test_broken.py"], cwd=root, env=os.environ)
    assert not result.ok
    assert result.passed == ("test_ok.py",)


def test_fail_fast_does_not_award_an_unselected_suite(project: Callable[..., Path]) -> None:
    root = project(a="def test_bad():\n    assert False\n", b="def test_hidden():\n    assert False\n")
    (root / "pytest.ini").write_text("[pytest]\naddopts = -k test_bad\n")
    result = run_tests(["test_a.py", "test_b.py"], cwd=root, env=os.environ, extra=("-x",))
    assert not result.ok
    assert result.empty == ()
    assert result.passed == ()


@pytest.mark.parametrize("marker", ["serial", "quarantine", "long"])
def test_empty_lanes_are_judged_across_the_suite(project: Callable[..., Path], marker: str) -> None:
    root = project(only=f"import pytest\n@pytest.mark.{marker}\ndef test_only():\n    pass\n")
    result = run_tests(["."], cwd=root, env=os.environ)
    assert result.ok
    assert result.tests == 1


def test_a_suite_without_test_files_is_green(project: Callable[..., Path]) -> None:
    root = project()
    result = run_tests(["."], cwd=root, env=os.environ)
    assert result.ok
    assert result.tests == 0


def test_an_explicit_manual_filter_may_select_zero_without_receipts(project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(broken="def test_broken():\n    assert False\n")
    monkeypatch.chdir(root)
    monkeypatch.delenv("GATE_RUNNER_PASSED", raising=False)
    outcome = run_tests(["."], cwd=root, env=os.environ, extra=("-k", "no_such_test"))
    assert outcome.ok
    assert outcome.tests == 0
    assert outcome.passed == ()
    assert main(["run", "--workers", "1", "--pytest-args=-k no_such_test", "."]) == 0
    report = root / "passed"
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(report))
    assert main(["run", "--workers", "1", "--pytest-args=-k no_such_test", "."]) == 1
    assert report.read_text() == ""
