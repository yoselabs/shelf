from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest
from gate_runner_python.cli import main
from gate_runner_python.stages import run_tests

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

pytestmark = pytest.mark.usefixtures("isolated_environment")


@pytest.fixture
def isolated_environment(monkeypatch: pytest.MonkeyPatch, _private_pool_sizing: None) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTEST_PLUGINS", "xdist.plugin,pytest_timeout")


@pytest.mark.parametrize("lane", ["parallel", "serial", "quarantine"])
def test_passed_test_temp_paths_are_removed_before_the_next_test(project: Callable[..., Path], lane: str) -> None:
    root = project(
        a="from pathlib import Path\nimport pytest\n"
        + (f"pytestmark = pytest.mark.{lane}\n" if lane != "parallel" else "")
        + "def test_first(tmp_path):\n    Path('previous').write_text(str(tmp_path))\n"
        "def test_next():\n    assert not Path(Path('previous').read_text()).exists()\n"
    )
    assert run_tests(["."], cwd=root, env=os.environ).ok


@pytest.mark.parametrize("stage", [("setup", 0), ("call", 2), ("teardown", 2)])
@pytest.mark.parametrize(
    "case",
    [
        (0, "assertion", True),
        (1, "assertion", False),
        (1, "No space left on device", True),
        (5, "No space left on device", True),
        (5, "assertion", False),
        (10, "No space left on device", False),
        (50, "No space left on device", False),
    ],
)
@pytest.mark.parametrize("resource", ["inodes", "bytes"])
def test_only_failures_on_a_full_temp_disk_are_not_judged(
    project: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, stage: tuple[str, int], case: tuple[int, str, bool], resource: str
) -> None:
    phase, workers = stage
    free, failure, unjudged = case
    root = project(a="def test_subject(broken):\n" + (f"    assert False, {failure!r}\n" if phase == "call" else "    pass\n"))
    inode_free, byte_free = (free, 50) if resource == "inodes" else (50, free)
    (root / "conftest.py").write_text(
        "import os\nimport pytest\n"
        "def pytest_sessionstart(session):\n"
        f"    os.statvfs = lambda path: os.statvfs_result((1, 1, 100, {byte_free}, {byte_free}, 100, {inode_free}, {inode_free}, 0, 255))\n"
        "@pytest.fixture\ndef broken():\n"
        + (f"    raise RuntimeError({failure!r})\n" if phase == "setup" else "    yield\n")
        + (f"    raise RuntimeError({failure!r})\n" if phase == "teardown" else "")
    )
    pending = root / "unjudged"
    passed = root / "passed"
    failed = root / "failed.json"
    monkeypatch.chdir(root)
    monkeypatch.setenv("GATE_RUNNER_UNJUDGED", str(pending))
    monkeypatch.setenv("GATE_RUNNER_PASSED", str(passed))
    monkeypatch.setenv("GATE_RUNNER_FAILURES", str(failed))
    assert main(["run", "--workers", str(workers), f"--pytest-args=-n {workers}", "."]) == 1
    assert passed.read_text() == ""
    assert pending.is_file() is unjudged
    if unjudged:
        reason = pending.read_text()
        assert "not judged: temp disk" in reason
        assert "not judged: temp disk /" in reason
        assert "machine overloaded" not in reason
        assert f"free inodes {inode_free}/100" in reason
        assert f"free bytes {byte_free}/100" in reason
        assert json.loads(failed.read_text()) == {}
    else:
        assert json.loads(failed.read_text()) == {".": ["test_a.py::test_subject"]}
