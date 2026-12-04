"""The done-gate: `done` is written only by checks run outside the agent; an exit code is never the verdict."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from gate_runner import CheckResult, Claim, Command, DoneCheck, DoneDoor, DoneGate, Outcome, Verdict, run_suite
from gate_runner.done import VerdictForgedError
from gate_runner.errors import GateError

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class Fixed:
    name: str
    outcome: Outcome
    ran: int = 0

    def run(self) -> CheckResult:
        self.ran += 1
        return CheckResult(self.name, self.outcome, "" if self.outcome is Outcome.PASSED else "saw red")


def _door(checks: list[DoneCheck], required: list[str]) -> tuple[DoneDoor, list[Verdict]]:
    written: list[Verdict] = []
    return DoneDoor(DoneGate(required, checks), written.append), written


def test_done_is_written_when_every_required_check_passed() -> None:
    door, written = _door([Fixed("tests", Outcome.PASSED), Fixed("tree", Outcome.PASSED)], ["tests", "tree"])
    verdict = door.finish(Claim("r1"))
    assert verdict.passed
    assert written == [verdict]
    assert verdict.report() == "verified: tests ok, tree ok"


def test_one_red_check_writes_nothing_and_names_itself() -> None:
    door, written = _door([Fixed("tests", Outcome.PASSED), Fixed("tree", Outcome.FAILED)], ["tests", "tree"])
    verdict = door.finish(Claim("r1"))
    assert not verdict.passed
    assert written == []
    assert "tree failed: saw red" in verdict.report()


def test_a_required_name_without_a_check_is_undefined_and_blocks_done() -> None:
    door, written = _door([Fixed("tests", Outcome.PASSED)], ["tests", "lint"])
    verdict = door.finish(Claim("r1"))
    assert [r.outcome for r in verdict.results] == [Outcome.PASSED, Outcome.UNDEFINED]
    assert written == []


def test_an_empty_suite_never_passes() -> None:
    door, written = _door([], [])
    assert not door.finish(Claim("r1")).passed
    assert written == []


def test_the_suite_runs_every_required_check_in_order_even_after_a_failure() -> None:
    first, second = Fixed("a", Outcome.FAILED), Fixed("b", Outcome.PASSED)
    results = run_suite(["b", "a"], [first, second])
    assert [r.name for r in results] == ["b", "a"]
    assert (first.ran, second.ran) == (1, 1)


def test_two_checks_with_one_name_are_refused() -> None:
    with pytest.raises(GateError):
        run_suite(["a"], [Fixed("a", Outcome.PASSED), Fixed("a", Outcome.PASSED)])


def test_a_verdict_cannot_be_forged() -> None:
    with pytest.raises(VerdictForgedError):
        Verdict("r1", (CheckResult("tests", Outcome.PASSED),))


def test_a_claim_carries_no_exit_code() -> None:
    assert list(Claim.__slots__) == ["run_id"]


def _py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_a_command_check_passes_on_exit_zero_and_fails_otherwise(tmp_path: Path) -> None:
    ok = Command("ok", _py("pass"), cwd=tmp_path).run()
    bad = Command("bad", _py("import sys; print('boom'); sys.exit(3)"), cwd=tmp_path).run()
    assert ok.outcome is Outcome.PASSED
    assert bad.outcome is Outcome.FAILED
    assert "exit 3: boom" in bad.detail


def test_a_command_that_prints_its_failure_but_exits_zero_is_the_commands_business_not_the_gates(tmp_path: Path) -> None:
    # the gate judges what the check says (its exit); a consumer wraps an executor so its failure becomes a non-zero exit
    assert Command("x", _py("print('auth missing')"), cwd=tmp_path).run().passed


def test_a_command_over_its_limit_is_timed_out(tmp_path: Path) -> None:
    result = Command("slow", _py("import time; time.sleep(30)"), cwd=tmp_path, timeout=0.3).run()
    assert result.outcome is Outcome.TIMED_OUT


def test_a_command_that_cannot_start_fails_with_the_reason(tmp_path: Path) -> None:
    result = Command("gone", ["/no/such/tool-xyz"], cwd=tmp_path).run()
    assert result.outcome is Outcome.FAILED
    assert "could not start" in result.detail
