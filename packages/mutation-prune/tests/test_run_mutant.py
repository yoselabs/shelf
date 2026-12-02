"""Only a pytest exit code of 1 is a kill: timeouts, crashes and collection errors are not."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from mutation_prune import KILL, run_mutant

if TYPE_CHECKING:
    from pathlib import Path

TESTS = {
    "test_pass.py": "def test_ok():\n    assert True\n",
    "test_fail.py": "def test_bad():\n    assert False\n",
    "test_broken.py": "import does_not_exist_anywhere\n\ndef test_x():\n    pass\n",
    "test_slow.py": "import time\n\ndef test_hang():\n    time.sleep(30)\n",
    "test_env.py": "import os\n\ndef test_mutant_is_live():\n    assert os.environ['MUTANT_UNDER_TEST'] == 'pkg.f__mutmut_1'\n",
    "test_path.py": "import os\n\ndef test_src_on_path():\n    assert 'mutated-src' in os.environ['PYTHONPATH']\n",
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name, body in TESTS.items():
        (tmp_path / name).write_text(body)
    return tmp_path


def go(tree: Path, test: str, *, timeout: float = 60, stop_first: bool = True, tmp_root: str | None = None) -> tuple[str, list[str]]:
    env = {"PATH": os.environ["PATH"]}
    return run_mutant(
        tree, tree / "mutated-src", "pkg.f__mutmut_1", [test], marks="", timeout=timeout, stop_first=stop_first, env=env, tmp_root=tmp_root
    )


def test_a_failing_test_kills_and_is_named(tree: Path) -> None:
    status, failed = go(tree, "test_fail.py::test_bad")
    assert (status, failed) == ("killed", ["test_fail.py::test_bad"])
    assert KILL == 1


def test_a_green_run_survives(tree: Path) -> None:
    assert go(tree, "test_pass.py::test_ok") == ("survived", [])


def test_a_collection_error_is_an_error_not_a_kill(tree: Path) -> None:
    status, detail = go(tree, "test_broken.py")
    assert status == "error"
    assert detail[0].startswith("exit ")


def test_a_hang_is_a_timeout_not_a_kill(tree: Path) -> None:
    assert go(tree, "test_slow.py::test_hang", timeout=2) == ("timeout", [])


def test_the_mutant_and_its_source_path_reach_the_tests(tree: Path) -> None:
    assert go(tree, "test_env.py::test_mutant_is_live") == ("survived", [])
    assert go(tree, "test_path.py::test_src_on_path") == ("survived", [])


def test_the_per_mutant_temp_folder_is_made_under_the_given_root_and_removed(tree: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    root = tmp_path_factory.mktemp("scratch")
    assert go(tree, "test_pass.py::test_ok", tmp_root=str(root)) == ("survived", [])
    assert list(root.iterdir()) == []
