"""A red fresh-clone gate names what failed: the step, its failing tests, its log's tail and a log path that outlives the clone.

The gate's output is printed by gate-runner's own `outline`, so a change of its format turns these red instead of silencing the row."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict

if TYPE_CHECKING:
    from blueprint.testing import Repo
from packages.blueprint.tests.gate_support import verdict_of

_MARK = "@LOG@"


def _red_gate(repo: Repo, step: str, log: str) -> None:
    """A `just check` that keeps `step`'s log under $GATE_LOG_ROOT and prints what gate-runner prints for it, red."""
    compact = pytest.importorskip("gate_runner.compact")
    steps = pytest.importorskip("gate_runner.steps")
    failed = steps.Step(step, 1, 3, log, log_path=_MARK)
    repo.write("gate-out.txt", "\n".join(compact.outline(steps.Report((failed,), 3))) + "\n")
    repo.write("step.log", log)
    repo.write(
        "gate.sh",
        f'mkdir -p "$GATE_LOG_ROOT/run1"\ncp step.log "$GATE_LOG_ROOT/run1/{step}.log"\n'
        f'sed "s|{_MARK}|$GATE_LOG_ROOT/run1/{step}.log|" gate-out.txt\nexit 1\n',
    )
    repo.write("justfile", "check:\n    @sh gate.sh\n")
    repo.commit()


def _evidence(repo: Repo) -> str:
    verdict, evidence = verdict_of(repo, "gate.clean-clone", audit=True)
    assert verdict is Verdict.FAILING
    return evidence


def _named_log(evidence: str) -> Path:
    found = re.search(r"log: (\S+?\.log)", evidence)
    assert found, evidence
    return Path(found[1])


def test_the_first_line_names_the_step_the_failing_tests_and_a_log_that_still_exists(repo: Repo) -> None:
    log = "".join(f"noise {n}\n" for n in range(1, 41)) + "FAILED tests/test_a.py::test_one - boom\n1 failed in 2s\n"
    _red_gate(repo, "test", log)
    evidence = _evidence(repo)
    headline = evidence.splitlines()[0]  # apply's closing line and the consumer replay keep this one line only
    assert "step test fails" in headline
    assert "tests/test_a.py::test_one" in headline
    assert _named_log(headline).read_text() == log
    assert "noise 40" in evidence
    assert "noise 1\n" not in evidence


def test_a_bats_failure_above_the_tail_is_still_named(repo: Repo) -> None:
    _red_gate(repo, "shell-test", "not ok 3 the .203 case\n" + "".join(f"# trace {n}\n" for n in range(40)))
    assert "not ok 3 the .203 case" in _evidence(repo).splitlines()[0]


def test_a_step_without_test_ids_shows_its_last_line_in_the_first_line(repo: Repo) -> None:
    _red_gate(repo, "lint", "a.py:1: E999\nFound 1 error\n")
    assert "Found 1 error" in _evidence(repo).splitlines()[0]


def test_a_gate_that_names_no_step_keeps_its_whole_output_and_shows_the_tail(repo: Repo) -> None:
    repo.write("justfile", "check:\n    @seq 1 40\n    @echo 'it broke'\n    @exit 1\n")
    repo.commit()
    evidence = _evidence(repo)
    assert "it broke" in evidence.splitlines()[0]
    assert "\n40\n" in evidence
    assert "\n2\n" in _named_log(evidence).read_text()


def test_the_log_outlives_a_removed_linked_worktree(repo: Repo, tmp_path: Path) -> None:
    # The consumer replay audits a throwaway worktree and removes it: the path it printed must still open.
    _red_gate(repo, "test", "FAILED tests/test_a.py::test_one\n")
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "-q", "--detach", str(linked))
    main = repo.root
    repo.root = linked
    try:
        named = _named_log(_evidence(repo))
    finally:
        repo.root = main
    repo.git("worktree", "remove", "--force", str(linked))
    assert named.is_file()


def test_a_recipe_after_the_green_steps_is_named_with_its_failing_tests(repo: Repo) -> None:
    # A repo's own `check-extra`: the steps' `gate ok` goes to stderr, the failing suite to stdout, above twenty passing lines.
    suite = "1..30\nnot ok 1 scratch prints its folder\n" + "".join(f"ok {n} fine\n" for n in range(2, 31))
    repo.write("suite.tap", suite)
    repo.write(
        "justfile",
        "check: steps shell-test\n\nsteps:\n    @echo 'gate ok: 11 steps, 275s' >&2\n\nshell-test:\n    @cat suite.tap\n    @exit 1\n",
    )
    repo.commit()
    headline = _evidence(repo).splitlines()[0]
    assert "recipe shell-test fails" in headline
    assert "not ok 1 scratch prints its folder" in headline
