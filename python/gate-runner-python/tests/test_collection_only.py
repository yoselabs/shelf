from __future__ import annotations

import io
import json
import os
import sys
from typing import TYPE_CHECKING

import pytest
from gate_runner import Receipts
from gate_runner.cli import main as gate_main
from gate_runner.machine_load import QuietMachine
from gate_runner_python.stages import Outcome, run_tests

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("_private_gate_history", "_private_unjudged")


@pytest.fixture
def _private_unjudged(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GATE_RUNNER_UNJUDGED", str(tmp_path / "unjudged"))


def _run(root: Path, *paths: str, extra: tuple[str, ...] = (), env: Mapping[str, str] | None = None) -> Outcome:
    quiet = QuietMachine(probe=lambda: False)
    return run_tests(list(paths), cwd=root, extra=extra, env=os.environ if env is None else env, machine=quiet)


@pytest.mark.parametrize("source", ["--collect-only", "--co", "environment", "config"])
@pytest.mark.parametrize("empty", [False, True])
def test_collection_only_never_passes_a_suite(project: Callable[..., Path], source: str, *, empty: bool) -> None:
    root = project(a="" if empty else "def test_ok():\n    pass\n")
    env = {**os.environ, "PYTEST_ADDOPTS": "", "BLUEPRINT_RELEASE_RETRY": str(root / "retry.json")}
    extra = (source,) if source.startswith("--") else ()
    if source == "environment":
        env["PYTEST_ADDOPTS"] = "--co"
    if source == "config":
        (root / "pytest.ini").write_text("[pytest]\naddopts = --collect-only\n")
    outcome = _run(root, "test_a.py", extra=extra, env=env)
    assert outcome.ok
    assert outcome.untrusted == ()
    assert outcome.passed == ()
    assert json.loads((root / "retry.json").read_text()) == {}


@pytest.mark.parametrize("option", ["--collect-only", "--co"])
def test_collection_only_writes_no_receipt_and_the_next_run_executes_every_test(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, option: str
) -> None:
    root = project(a="from pathlib import Path\ndef test_ok():\n    Path('ran').touch()\n")
    monkeypatch.setenv("BLUEPRINT_RELEASE_RETRY", str(root / "retry.json"))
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
    plan = "test_a.py\tkey\n"
    assert gate_main([*args, f"--pytest-args={option}"], stdin=io.StringIO(plan)) == 0
    assert not Receipts(receipts).has("test_a.py", "key")
    assert not (root / "ran").exists()
    assert gate_main(args, stdin=io.StringIO(plan)) == 0
    assert (root / "ran").exists()
    assert Receipts(receipts).has("test_a.py", "key")


@pytest.mark.parametrize("option", ["--collect-only", "--co"])
def test_collection_only_still_fails_collection_errors(project: Callable[..., Path], option: str) -> None:
    root = project(a="raise RuntimeError('collection failed')\n")
    outcome = _run(root, "test_a.py", extra=(option,))
    assert not outcome.ok
    assert outcome.passed == ()
