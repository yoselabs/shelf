from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

from gate_runner.errors import GateError
from gate_runner.runner import run_runner

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

__all__ = [
    "CheckResult",
    "Claim",
    "Command",
    "DoneCheck",
    "DoneDoor",
    "DoneGate",
    "Outcome",
    "Verdict",
    "VerdictForgedError",
    "run_suite",
]

_SEAL: Final = object()
NO_LIMIT_S: Final = 7 * 24 * 3600.0


class VerdictForgedError(GateError):
    pass


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    UNDEFINED = "undefined"


@dataclass(frozen=True, slots=True)
class CheckResult:
    name: str
    outcome: Outcome
    detail: str = ""

    @property
    def passed(self) -> bool:
        return self.outcome is Outcome.PASSED


class DoneCheck(Protocol):
    name: str

    def run(self) -> CheckResult: ...


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    argv: Sequence[str]
    cwd: Path | None = None
    timeout: float | None = None
    env: Mapping[str, str] | None = None

    def run(self) -> CheckResult:
        tail: list[str] = []

        def keep(line: str) -> None:
            if line.strip():
                tail[:] = [*tail[-4:], line.strip()]

        try:
            limit = self.timeout if self.timeout is not None else NO_LIMIT_S
            result = run_runner(self.argv, [], cwd=self.cwd or Path.cwd(), wall=limit, idle=limit, on_output=keep, env=self.env)
        except OSError as error:
            return CheckResult(self.name, Outcome.FAILED, f"could not start {self.argv[0]!r}: {error.strerror or error}")
        if result.stopped is not None:
            return CheckResult(self.name, Outcome.TIMED_OUT, f"stopped after {self.timeout}s")
        if result.returncode == 0:
            return CheckResult(self.name, Outcome.PASSED)
        last = tail[-1] if tail else "no output"
        code = "a signal" if result.returncode is None else f"exit {result.returncode}"
        return CheckResult(self.name, Outcome.FAILED, f"ended by {code}: {last}")


def run_suite(required: Sequence[str], checks: Sequence[DoneCheck]) -> tuple[CheckResult, ...]:
    by_name = {check.name: check for check in checks}
    if len(by_name) != len(checks):
        message = "two checks share a name"
        raise GateError(message)
    return tuple(
        by_name[name].run() if name in by_name else CheckResult(name, Outcome.UNDEFINED, "no check is defined under this name")
        for name in required
    )


@dataclass(frozen=True, slots=True)
class Claim:
    run_id: str


@dataclass(frozen=True, slots=True)
class Verdict:
    run_id: str
    results: tuple[CheckResult, ...]
    seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.seal is not _SEAL:
            message = "a Verdict is made by DoneGate.judge, not by hand"
            raise VerdictForgedError(message)

    @property
    def passed(self) -> bool:
        return bool(self.results) and all(result.passed for result in self.results)

    def report(self) -> str:
        if self.passed:
            return "verified: " + ", ".join(f"{result.name} ok" for result in self.results)
        if not self.results:
            return "not verified: no checks ran"
        bad = [result for result in self.results if not result.passed]
        return "not verified: " + "; ".join(f"{result.name} {result.outcome}: {result.detail}" for result in bad)


@dataclass(frozen=True, slots=True)
class DoneGate:
    required: Sequence[str]
    checks: Sequence[DoneCheck]

    def judge(self, claim: Claim) -> Verdict:
        return Verdict(claim.run_id, run_suite(self.required, self.checks), _SEAL)


class DoneDoor:
    def __init__(self, gate: DoneGate, write_done: Callable[[Verdict], None]) -> None:
        self._gate = gate
        self._write_done = write_done

    def finish(self, claim: Claim) -> Verdict:
        verdict = self._gate.judge(claim)
        if verdict.passed:
            self._write_done(verdict)
        return verdict
