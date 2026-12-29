from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from gate_runner_python.durations import package_of, summarize

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(params=["packages/", ""])
def prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> str:
    prefix = str(request.param)
    (tmp_path / "pyproject.toml").write_text(f'[tool.uv.workspace]\nmembers=["{prefix}*"]\n')
    for name in ("gate-runner", "p0", "p1", "p2"):
        directory = tmp_path / prefix / name
        directory.mkdir(parents=True)
        (directory / "pyproject.toml").write_text(f'[project]\nname="{name}"\n')
    monkeypatch.chdir(tmp_path)
    return prefix


def test_a_test_belongs_to_its_package_folder_or_its_first_folder_or_the_root(prefix: str) -> None:
    assert package_of(f"{prefix}gate-runner/tests/test_x.py::test_a") == f"{prefix}gate-runner"
    assert package_of("tests/test_x.py::test_a") == "tests"
    assert package_of("test_x.py::test_a") == "."


def test_the_summary_lists_the_slowest_tests_the_top_five_and_seconds_per_package(prefix: str) -> None:
    seconds = {f"{prefix}p{n % 3}/tests/t.py::test_{n}": float(n) for n in range(1, 11)}
    body = summarize(seconds, keep=7)
    assert [row["seconds"] for row in body["slowest"]] == [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0]
    assert body["top5"] == [f"{n}.0s {prefix}p{n % 3}/tests/t.py::test_{n}" for n in (10, 9, 8, 7, 6)]
    assert body["packages"] == {f"{prefix}p1": 22.0, f"{prefix}p0": 18.0, f"{prefix}p2": 15.0}
