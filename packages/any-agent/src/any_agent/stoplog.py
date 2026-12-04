"""The durable record of one stop: the intent before any signal, the report after, then the observation that the tree is gone.

A caller keeps a `StopRecord` in its own store (one row, `model_dump_json`) and moves it with `RunHooks.before_stop` / `after_stop`:
`StopRecord.requested(intent, now)` before the signals, `.reported(report, now)` after, `.gone(now)` once `reconcile` has observed the
worker and every survivor gone. The record validates itself (a delivered signal was attempted; a phase carries exactly its facts), so a
store cannot hold a state the machine cannot reach. Recovery only reads these facts: neither an intent nor a missing report authorizes
another stop.
"""

from __future__ import annotations

import enum
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, model_validator

from any_agent import stop
from any_agent.procs import StopReport, Worker
from any_agent.stop import StopCause, StopReason

if TYPE_CHECKING:
    from collections.abc import Callable

    from any_agent.supervisor import StopIntent


class Phase(enum.StrEnum):
    REQUESTED = "requested"
    REPORTED = "reported"
    OBSERVED_GONE = "observed_gone"


class Identity(BaseModel):
    """The exact process: its pid, process group, start token and boot id (the same four facts as `procs.Worker`)."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    pid: int = Field(gt=0)
    pgid: int = Field(gt=0)
    start: str = Field(min_length=1, max_length=200)
    boot: str = Field(min_length=1, max_length=200)

    @classmethod
    def of(cls, worker: Worker) -> Identity:
        return cls(pid=worker.pid, pgid=worker.pgid, start=worker.start, boot=worker.boot)

    def worker(self) -> Worker:
        return Worker(pid=self.pid, pgid=self.pgid, start=self.start, boot=self.boot)


class Survivor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    pid: int = Field(gt=0)
    start: str | None = Field(default=None, max_length=200)


class StopProof(BaseModel):
    """What the signal calls did (a `procs.StopReport` kept): attempted, delivered, who outlived both."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    term_attempted: bool
    term_delivered: bool
    kill_attempted: bool
    kill_delivered: bool
    survivors: tuple[Survivor, ...]
    error: bool

    @model_validator(mode="after")
    def consistent(self) -> StopProof:
        if (self.term_delivered and not self.term_attempted) or (self.kill_delivered and not self.kill_attempted):
            msg = "a delivered signal must have been attempted"
            raise ValueError(msg)
        return self

    @classmethod
    def of(cls, report: StopReport) -> StopProof:
        return cls(
            term_attempted=report.term_sent,
            term_delivered=report.term_delivered,
            kill_attempted=report.kill_sent,
            kill_delivered=report.kill_delivered,
            survivors=tuple(Survivor(pid=each.pid, start=each.start) for each in report.survivors),
            error=report.error,
        )


class StopRecord(BaseModel):
    """One stop and how far it got: `requested` (intent durable, no report), `reported` (signals went out), `observed_gone`."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    worker: Identity
    reason: StopReason
    requested_signal: int = Field(gt=0, le=127)
    trigger_signal: int | None = Field(default=None, gt=0, le=127)
    requested_at: float
    phase: Phase = Phase.REQUESTED
    reported_at: float | None = None
    proof: StopProof | None = None
    observed_gone_at: float | None = None

    @model_validator(mode="after")
    def consistent(self) -> StopRecord:
        if (self.proof is None) != (self.reported_at is None):
            msg = "a reported stop requires its report and time"
            raise ValueError(msg)
        if self.phase == Phase.REQUESTED and self.proof is not None:
            msg = "an intent cannot contain a report"
            raise ValueError(msg)
        if self.phase == Phase.REPORTED and self.proof is None:
            msg = "a reported stop requires its report"
            raise ValueError(msg)
        if (self.phase == Phase.OBSERVED_GONE) != (self.observed_gone_at is not None):
            msg = "a gone observation requires its time"
            raise ValueError(msg)
        return self

    @property
    def cause(self) -> StopCause:
        return self.reason.cause

    @classmethod
    def requested(cls, intent: StopIntent, now: float) -> StopRecord:
        """The record to commit in `RunHooks.before_stop`, before any signal."""
        return cls(
            worker=Identity.of(intent.worker),
            reason=StopReason(intent.reason),
            requested_signal=intent.first_signal,
            trigger_signal=intent.trigger_signal,
            requested_at=now,
        )

    def matches(self, intent: StopIntent) -> bool:
        """Whether `intent` is the one this record committed (the check `after_stop` makes before recording its report)."""
        return self == type(self).requested(intent, self.requested_at)

    def reported(self, report: StopReport, now: float) -> StopRecord:
        if self.phase != Phase.REQUESTED:
            msg = "only a requested stop takes a report"
            raise ValueError(msg)
        return self.model_copy(update={"phase": Phase.REPORTED, "proof": StopProof.of(report), "reported_at": now})

    def gone(self, now: float) -> StopRecord:
        if self.phase == Phase.OBSERVED_GONE:
            return self
        return self.model_copy(update={"phase": Phase.OBSERVED_GONE, "observed_gone_at": now})

    def describe(self, rc: int | None = None) -> str:
        """The plain sentence for this stop (`stop.describe_stop`'s, from what was kept)."""
        facts = stop.StopFacts(cause=self.cause, requested_signal=self.requested_signal, trigger_signal=self.trigger_signal)
        return stop.sentence(facts, self.proof, rc, gone=self.observed_gone_at is not None)


def reconcile(record: StopRecord, gone: Callable[[Worker], bool], now: float) -> StopRecord:
    """Observe only. The record moves to `observed_gone` when the worker and every survivor of its report are gone (a survivor with no
    start token cannot be told from a reused pid, so it is not); a live or unknown one leaves the record as it was."""
    if not gone(record.worker.worker()):
        return record
    if record.proof is not None:
        for survivor in record.proof.survivors:
            if survivor.start is None or not gone(
                Worker(pid=survivor.pid, pgid=record.worker.pgid, start=survivor.start, boot=record.worker.boot)
            ):
                return record
    return record.gone(now)
