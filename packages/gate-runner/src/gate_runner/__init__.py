"""gate-runner: remember what already passed under a key of what it ran on; run a stack's tests on the rest under a lease and limits."""

from __future__ import annotations

from gate_runner.done import CheckResult, Claim, Command, DoneCheck, DoneDoor, DoneGate, Outcome, Verdict, run_suite
from gate_runner.plan import Resources, detect, too_wide, workers
from gate_runner.receipts import Receipts, key
from gate_runner.runner import RunResult, run_runner
from gate_runner.state import GateState
from gate_runner.steps import note

__all__ = [
    "CheckResult",
    "Claim",
    "Command",
    "DoneCheck",
    "DoneDoor",
    "DoneGate",
    "GateState",
    "Outcome",
    "Receipts",
    "Resources",
    "RunResult",
    "Verdict",
    "detect",
    "key",
    "note",
    "run_runner",
    "run_suite",
    "too_wide",
    "workers",
]
