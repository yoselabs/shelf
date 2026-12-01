"""The slowest tests and the seconds per package, from a table of test seconds (shelf-sr4a)."""

from __future__ import annotations

from gate_runner_python.durations import package_of, summarize


def test_a_test_belongs_to_its_package_folder_or_its_first_folder_or_the_root() -> None:
    assert package_of("packages/gate-runner/tests/test_x.py::test_a") == "packages/gate-runner"
    assert package_of("tests/test_x.py::test_a") == "tests"
    assert package_of("test_x.py::test_a") == "."


def test_the_summary_lists_the_slowest_tests_the_top_five_and_seconds_per_package() -> None:
    seconds = {f"packages/p{n % 3}/tests/t.py::test_{n}": float(n) for n in range(1, 11)}
    body = summarize(seconds, keep=7)
    assert [row["seconds"] for row in body["slowest"]] == [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0]
    assert body["top5"] == [f"{n}.0s packages/p{n % 3}/tests/t.py::test_{n}" for n in (10, 9, 8, 7, 6)]
    assert body["packages"] == {"packages/p1": 22.0, "packages/p0": 18.0, "packages/p2": 15.0}  # by seconds, slowest first
