"""Why a worker's tree was stopped, as closed vocabularies, and one plain sentence that says it.

`StopReason` is the supervisor's own word for the initiating condition (what `StopIntent.reason` carries); `StopCause` is what it means
to a person (a deadline, inactivity, a lost parent). `StopReason.cause` is the one map between them, so no caller keeps a table of
magic strings. `describe_stop` turns an intent and its report into the sentence; `stoplog` keeps the same facts durably.
"""

from __future__ import annotations

import enum
import signal
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_agent.procs import StopReport
    from any_agent.supervisor import StopIntent


class Delivery(Protocol):
    """What the signal calls of one stop did: a `procs.StopReport` as it happened, a `stoplog.StopProof` as it was kept."""

    @property
    def term_delivered(self) -> bool: ...
    @property
    def kill_delivered(self) -> bool: ...
    @property
    def error(self) -> bool: ...
    @property
    def survivors(self) -> Sequence[object]: ...


class StopCause(enum.StrEnum):
    """What a stop means: the closed vocabulary a person or a hold reads."""

    DEADLINE = "deadline"
    FIRST_OUTPUT = "first_output"
    INACTIVITY = "inactivity"
    STALLED = "stalled"
    ANSWER = "answer"
    POLICY = "policy"
    LIMIT = "limit"
    CREDIT = "credit"
    AUTHENTICATION = "authentication"
    NETWORK = "network"
    WATCHDOG = "watchdog"
    ENTRY_SIGNAL = "entry_signal"
    INTERRUPT = "interrupt"
    PARENT_LOST = "parent_lost"
    CALLER_EXIT = "caller_exit"


class StopReason(enum.StrEnum):
    """The supervisor's initiating condition, the value of `StopIntent.reason`: the first nine are watchers and rules, the last four
    are the supervising process itself leaving."""

    TIMEOUT = "timeout"
    SECRET = "secret"
    ANSWER = "answer"
    HUNG_FIRST_EVENT = "hung:first_event"
    HUNG_SILENCE = "hung:silence"
    HUNG_STALL = "hung:stall"
    STALL = "stall"
    LIMIT = "limit"
    CREDIT = "credit"
    LOGGED_OUT = "logged_out"
    NETWORK = "network"
    WATCHDOG = "watchdog"
    ENTRY_SIGNAL = "entry_signal"
    INTERRUPT = "interrupt"
    PARENT_GONE = "parent_gone"
    CALLER = "caller"

    @property
    def cause(self) -> StopCause:
        return _CAUSES[self]


_CAUSES = {
    StopReason.TIMEOUT: StopCause.DEADLINE,
    StopReason.SECRET: StopCause.POLICY,
    StopReason.ANSWER: StopCause.ANSWER,
    StopReason.HUNG_FIRST_EVENT: StopCause.FIRST_OUTPUT,
    StopReason.HUNG_SILENCE: StopCause.INACTIVITY,
    StopReason.HUNG_STALL: StopCause.STALLED,
    StopReason.STALL: StopCause.STALLED,
    StopReason.LIMIT: StopCause.LIMIT,
    StopReason.CREDIT: StopCause.CREDIT,
    StopReason.LOGGED_OUT: StopCause.AUTHENTICATION,
    StopReason.NETWORK: StopCause.NETWORK,
    StopReason.WATCHDOG: StopCause.WATCHDOG,
    StopReason.ENTRY_SIGNAL: StopCause.ENTRY_SIGNAL,
    StopReason.INTERRUPT: StopCause.INTERRUPT,
    StopReason.PARENT_GONE: StopCause.PARENT_LOST,
    StopReason.CALLER: StopCause.CALLER_EXIT,
}

_WHY = {
    StopCause.DEADLINE: "its attempt deadline expired",
    StopCause.FIRST_OUTPUT: "its deadline for the first output expired",
    StopCause.INACTIVITY: "its inactivity deadline expired",
    StopCause.STALLED: "its response stalled",
    StopCause.ANSWER: "its answer grace period ended",
    StopCause.POLICY: "its activity violated the execution policy",
    StopCause.LIMIT: "its usage limit was reached",
    StopCause.CREDIT: "its account credit was exhausted",
    StopCause.AUTHENTICATION: "its authentication was lost",
    StopCause.NETWORK: "its network connection failed",
    StopCause.WATCHDOG: "its execution watchdog requested a stop",
    StopCause.ENTRY_SIGNAL: "its entry received a signal",
    StopCause.INTERRUPT: "its entry was interrupted",
    StopCause.PARENT_LOST: "its supervising parent disappeared",
    StopCause.CALLER_EXIT: "its supervising call exited exceptionally",
}
_SIGNALS: dict[int, str] = {signal.SIGHUP: "SIGHUP", signal.SIGINT: "SIGINT", signal.SIGKILL: "SIGKILL", signal.SIGTERM: "SIGTERM"}


def signal_name(number: int) -> str:
    return _SIGNALS.get(number, f"signal {number}")


def describe_exit(rc: int | None) -> str | None:
    """The sentence for a worker that ended by a signal with no stop of ours on record; None when it did not."""
    if rc is None or rc >= 0:
        return None
    return f"The agent ended with {signal_name(-rc)}; no sender or stop cause is recorded."


def sentence(
    cause: StopCause,
    requested_signal: int,
    trigger_signal: int | None,
    report: Delivery | None,
    rc: int | None,
    *,
    gone: bool,
) -> str:
    """The one explanation of a stop: who asked, why, what the signal calls did, whether the tree is proven gone."""
    delivered = report is not None and (report.term_delivered or report.kill_delivered)
    text = ""
    if trigger_signal is not None:
        text = f"The entry received {signal_name(trigger_signal)}; the sender of the entry signal is unknown. "
    if delivered:
        text += "The supervisor sent " + ("SIGTERM" if report is not None and report.term_delivered else "SIGKILL")
    else:
        text += f"The supervisor requested an agent stop with {signal_name(requested_signal)}"
    text += " because " + _WHY[cause] + "."
    if report is not None and report.term_delivered and report.kill_delivered:
        text += " It escalated to SIGKILL."
    if not delivered:
        text += " No signal delivery was confirmed."
    if report is not None and (report.error or report.survivors):
        text += " The stop did not prove that the agent's whole process tree ended."
    if rc is not None and rc < 0:
        text += f" The agent ended with {signal_name(-rc)}."
    if gone:
        text += " The recorded agent and its process group were subsequently observed gone."
    return text


def describe_stop(intent: StopIntent, report: StopReport | None = None, rc: int | None = None) -> str:
    """One plain sentence for a stop: the initiating condition, the signals sent and whether they landed, survivors, the exit signal.
    `report` None = the stop was requested and its report is not in yet."""
    return sentence(StopReason(intent.reason).cause, intent.first_signal, intent.trigger_signal, report, rc, gone=False)
