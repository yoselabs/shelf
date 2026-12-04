"""StopReason and StopCause: every reason the supervisor can give has a cause and a sentence; stoplog keeps a stop as validated facts."""

import signal

import pytest
from pydantic import ValidationError

from any_agent import StopCause, StopIntent, StopReason, describe_stop, stoplog
from any_agent.procs import StopReport, Survivor, Worker
from any_agent.stop import describe_exit

WORKER = Worker(pid=42, pgid=42, start="s1", boot="b1")


def intent(reason: StopReason, trigger: int | None = None) -> StopIntent:
    return StopIntent(worker=WORKER, reason=reason, trigger_signal=trigger)


@pytest.mark.parametrize("reason", list(StopReason))
def test_every_reason_has_a_cause_and_a_sentence(reason: StopReason) -> None:
    assert isinstance(reason.cause, StopCause)
    assert "because its" in describe_stop(intent(reason))


def test_the_reasons_are_the_supervisors_own_words() -> None:
    assert StopReason("hung:silence").cause is StopCause.INACTIVITY
    assert StopReason("timeout") == "timeout" and StopReason("parent_gone").cause is StopCause.PARENT_LOST
    with pytest.raises(ValueError, match="nonsense"):
        StopReason("nonsense")


def test_a_stop_is_told_with_its_signals_survivors_and_exit() -> None:
    sent = StopReport(term_sent=True, term_delivered=True, kill_sent=True, kill_delivered=True, survivors=[Survivor(pid=7, start=None)])
    text = describe_stop(intent(StopReason.ENTRY_SIGNAL, signal.SIGTERM), sent, rc=-9)
    assert "The entry received SIGTERM" in text and "escalated to SIGKILL" in text
    assert "did not prove" in text and text.endswith("The agent ended with SIGKILL.")
    assert "No signal delivery was confirmed" in describe_stop(intent(StopReason.TIMEOUT))


def test_an_exit_by_signal_with_no_stop_on_record_is_still_told() -> None:
    assert describe_exit(-15) is not None and "SIGTERM" in str(describe_exit(-15))
    assert describe_exit(0) is None and describe_exit(None) is None


def test_the_record_moves_requested_reported_gone_and_says_the_same_sentence() -> None:
    record = stoplog.StopRecord.requested(intent(StopReason.HUNG_STALL), 1.0)
    assert record.phase is stoplog.Phase.REQUESTED and record.cause is StopCause.STALLED and record.matches(intent(StopReason.HUNG_STALL))
    assert not record.matches(intent(StopReason.TIMEOUT))
    report = StopReport(term_sent=True, term_delivered=True)
    reported = record.reported(report, 2.0)
    assert reported.proof is not None and reported.describe() == describe_stop(intent(StopReason.HUNG_STALL), report)
    done = reported.gone(3.0)
    assert done.phase is stoplog.Phase.OBSERVED_GONE and done.describe().endswith("observed gone.")
    assert stoplog.StopRecord.model_validate_json(done.model_dump_json()) == done


def test_the_record_cannot_hold_a_state_the_machine_cannot_reach() -> None:
    record = stoplog.StopRecord.requested(intent(StopReason.TIMEOUT), 1.0)
    with pytest.raises(ValidationError, match="requires its report and time"):
        record.model_copy(update={"reported_at": 2.0}).model_validate(record.model_copy(update={"reported_at": 2.0}).model_dump())
    with pytest.raises(ValidationError, match="must have been attempted"):
        stoplog.StopProof(term_attempted=False, term_delivered=True, kill_attempted=False, kill_delivered=False, survivors=(), error=False)
    with pytest.raises(ValueError, match="only a requested"):
        record.reported(StopReport(), 2.0).reported(StopReport(), 3.0)


def test_reconcile_waits_for_the_worker_and_every_survivor_with_a_start_token() -> None:
    survivor = Survivor(pid=7, start="s7")
    record = stoplog.StopRecord.requested(intent(StopReason.TIMEOUT), 1.0).reported(StopReport(term_sent=True, survivors=[survivor]), 2.0)
    assert stoplog.reconcile(record, lambda w: w.pid != 42, 3.0) is record
    assert stoplog.reconcile(record, lambda w: w.pid != 7, 3.0) is record
    assert stoplog.reconcile(record, lambda w: True, 3.0).phase is stoplog.Phase.OBSERVED_GONE
    unknown = stoplog.StopRecord.requested(intent(StopReason.TIMEOUT), 1.0).reported(
        StopReport(survivors=[Survivor(pid=7, start=None)]), 2.0
    )
    assert stoplog.reconcile(unknown, lambda w: True, 3.0) is unknown
