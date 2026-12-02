"""A stage runs each mutant in parallel and caches the result by diff, tests and test files."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


from mutation_prune import MutantResult
from mutation_prune.runs import run_stage


class Runner:
    def __init__(self, killing: set[str]) -> None:
        self.calls: list[tuple[str, list[str], bool]] = []
        self.killing = killing

    def __call__(self, mutant: str, tests: list[str], _timeout: float, stop_first: bool) -> tuple[str, list[str]]:
        self.calls.append((mutant, tests, stop_first))
        return ("killed", [tests[0]]) if mutant in self.killing else ("survived", [])


def stage(
    runner: Runner,
    cache: Path,
    jobs: dict[str, list[str]],
    diffs: dict[str, str],
    *,
    files: dict[str, str] | None = None,
    stop_first: bool = True,
) -> dict[str, MutantResult]:
    return run_stage(
        "a",
        jobs,
        diffs=diffs,
        durations={},
        cache_file=cache,
        file_hash=files or {},
        workers=2,
        stop_first=stop_first,
        runner=runner,
    )


def test_results_carry_status_failed_tests_and_how_many_ran(tmp_path: Path) -> None:
    runner = Runner({"m1"})
    got = stage(runner, tmp_path / "c.json", {"m1": ["t.py::a", "t.py::b"], "m2": ["t.py::a"]}, {"m1": "d1", "m2": "d2"})
    assert got == {"m1": MutantResult("killed", ["t.py::a"], 2), "m2": MutantResult("survived", [], 1)}


def test_a_mutant_with_no_covering_test_is_not_run(tmp_path: Path) -> None:
    runner = Runner(set())
    got = stage(runner, tmp_path / "c.json", {"m1": []}, {"m1": "d"})
    assert got == {"m1": MutantResult("no tests", [], 0)}
    assert runner.calls == []


def test_a_repeat_reruns_only_what_changed(tmp_path: Path) -> None:
    cache = tmp_path / "sub" / "c.json"
    jobs = {"m1": ["t.py::a"], "m2": ["t.py::a"]}
    first = Runner({"m1"})
    stage(first, cache, jobs, {"m1": "d1", "m2": "d2"}, files={"t.py": "h1"})
    again = Runner({"m1"})
    stage(again, cache, jobs, {"m1": "d1", "m2": "d2"}, files={"t.py": "h1"})
    assert again.calls == []
    edited = Runner({"m1"})
    stage(edited, cache, jobs, {"m1": "d1", "m2": "CHANGED"}, files={"t.py": "h1"})
    assert [c[0] for c in edited.calls] == ["m2"]
    test_edited = Runner({"m1"})
    stage(test_edited, cache, jobs, {"m1": "d1", "m2": "CHANGED"}, files={"t.py": "h2"})
    assert sorted(c[0] for c in test_edited.calls) == ["m1", "m2"]


def test_stop_first_is_part_of_the_cache_key(tmp_path: Path) -> None:
    cache = tmp_path / "c.json"
    stage(Runner(set()), cache, {"m1": ["t.py::a"]}, {"m1": "d"}, stop_first=True)
    other = Runner(set())
    stage(other, cache, {"m1": ["t.py::a"]}, {"m1": "d"}, stop_first=False)
    assert other.calls == [("m1", ["t.py::a"], False)]
