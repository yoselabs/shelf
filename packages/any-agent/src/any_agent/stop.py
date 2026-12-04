"""Why a worker's tree was stopped, as closed vocabularies, and one plain sentence that says it.

`StopReason` is the supervisor's own word for the initiating condition (what `StopIntent.reason` carries); `StopCause` is what it means
to a person (a deadline, inactivity, a lost parent). `StopReason.cause` is the one map between them, so no caller keeps a table of
magic strings. `describe_stop` turns an intent and its report into the sentence; `stoplog` keeps the same facts durably.
"""

from __future__ import annotations

import enum
import signal
from typing import TYPE_CHECKING, Protocol, assert_never

from any_agent._json import record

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

    @property
    def why(self) -> str:  # noqa: C901, PLR0911, PLR0912 - one arm per member, total through assert_never
        """The clause that says why a stop of this cause was made."""
        match self:
            case StopCause.DEADLINE:
                return "its attempt deadline expired"
            case StopCause.FIRST_OUTPUT:
                return "its deadline for the first output expired"
            case StopCause.INACTIVITY:
                return "its inactivity deadline expired"
            case StopCause.STALLED:
                return "its response stalled"
            case StopCause.ANSWER:
                return "its answer grace period ended"
            case StopCause.POLICY:
                return "its activity violated the execution policy"
            case StopCause.LIMIT:
                return "its usage limit was reached"
            case StopCause.CREDIT:
                return "its account credit was exhausted"
            case StopCause.AUTHENTICATION:
                return "its authentication was lost"
            case StopCause.NETWORK:
                return "its network connection failed"
            case StopCause.WATCHDOG:
                return "its execution watchdog requested a stop"
            case StopCause.ENTRY_SIGNAL:
                return "its entry received a signal"
            case StopCause.INTERRUPT:
                return "its entry was interrupted"
            case StopCause.PARENT_LOST:
                return "its supervising parent disappeared"
            case StopCause.CALLER_EXIT:
                return "its supervising call exited exceptionally"
            case _:
                assert_never(self)


class StopReason(enum.StrEnum):
    """The supervisor's initiating condition, the value of `StopIntent.reason`: watchers and rules first, then the supervising process
    itself leaving. `cause` is what it means."""

    TIMEOUT = "timeout"
    DENIED_PATH = "secret"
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
    def cause(self) -> StopCause:  # noqa: C901, PLR0911, PLR0912 - one arm per member, total through assert_never
        match self:
            case StopReason.TIMEOUT:
                return StopCause.DEADLINE
            case StopReason.DENIED_PATH:
                return StopCause.POLICY
            case StopReason.ANSWER:
                return StopCause.ANSWER
            case StopReason.HUNG_FIRST_EVENT:
                return StopCause.FIRST_OUTPUT
            case StopReason.HUNG_SILENCE:
                return StopCause.INACTIVITY
            case StopReason.HUNG_STALL | StopReason.STALL:
                return StopCause.STALLED
            case StopReason.LIMIT:
                return StopCause.LIMIT
            case StopReason.CREDIT:
                return StopCause.CREDIT
            case StopReason.LOGGED_OUT:
                return StopCause.AUTHENTICATION
            case StopReason.NETWORK:
                return StopCause.NETWORK
            case StopReason.WATCHDOG:
                return StopCause.WATCHDOG
            case StopReason.ENTRY_SIGNAL:
                return StopCause.ENTRY_SIGNAL
            case StopReason.INTERRUPT:
                return StopCause.INTERRUPT
            case StopReason.PARENT_GONE:
                return StopCause.PARENT_LOST
            case StopReason.CALLER:
                return StopCause.CALLER_EXIT
            case _:
                assert_never(self)


_SIGNALS: dict[int, str] = {signal.SIGHUP: "SIGHUP", signal.SIGINT: "SIGINT", signal.SIGKILL: "SIGKILL", signal.SIGTERM: "SIGTERM"}


def signal_name(number: int) -> str:
    return _SIGNALS.get(number, f"signal {number}")


def describe_exit(rc: int | None) -> str | None:
    """The sentence for a worker that ended by a signal with no stop of ours on record; None when it did not."""
    if rc is None or rc >= 0:
        return None
    return f"The agent ended with {signal_name(-rc)}; no sender or stop cause is recorded."


@record
class StopFacts:
    """What was asked: why (`cause`), the first signal requested, and the signal the supervising process itself took, if that is why."""

    cause: StopCause
    requested_signal: int
    trigger_signal: int | None = None


def sentence(facts: StopFacts, report: Delivery | None, rc: int | None, *, gone: bool) -> str:
    """The one explanation of a stop: who asked, why, what the signal calls did, whether the tree is proven gone."""
    cause, requested_signal, trigger_signal = facts.cause, facts.requested_signal, facts.trigger_signal
    delivered = report is not None and (report.term_delivered or report.kill_delivered)
    text = ""
    if trigger_signal is not None:
        text = f"The entry received {signal_name(trigger_signal)}; the sender of the entry signal is unknown. "
    if delivered:
        text += "The supervisor sent " + ("SIGTERM" if report is not None and report.term_delivered else "SIGKILL")
    else:
        text += f"The supervisor requested an agent stop with {signal_name(requested_signal)}"
    text += " because " + cause.why + "."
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
    facts = StopFacts(cause=intent.reason.cause, requested_signal=intent.first_signal, trigger_signal=intent.trigger_signal)
    return sentence(facts, report, rc, gone=False)
