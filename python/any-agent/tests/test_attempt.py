import sys
from pathlib import Path
from typing import override

import pytest

from any_agent import (
    ClaudeHarness,
    CodexHarness,
    ContextUsage,
    LaunchSpec,
    NullSink,
    RunOutcome,
    Stop,
    Summary,
    UnsupportedModel,
    attempt_outcome,
    finish_attempt,
    run,
)
from any_agent.events import Msg


@pytest.mark.parametrize(
    ("raw", "state", "reason"),
    [
        (RunOutcome(rc=0, summary=Summary(rc=0, text="answer")), "done", ""),
        (RunOutcome(rc=1, summary=Summary(rc=1, vendor="rate limit exceeded")), "failed", "rate_limited"),
        (RunOutcome(rc=-15, stop="answer", summary=Summary(rc=-15, stands=True)), "done", ""),
        (RunOutcome(rc=-15, stop="answer", timed_out=True, summary=Summary(rc=-15, stands=True)), "failed", "timeout"),
        (RunOutcome(watch=Stop(why="credit", msg="spent")), "failed", "credit_exhausted"),
        (RunOutcome(stop="caller", summary=Summary(check=False)), "stopped", "caller"),
    ],
)
def test_classified_attempt(raw, state, reason):
    verdict = attempt_outcome(raw)
    assert (verdict.state, verdict.reason) == (state, reason)


def test_failed_model_launch_carries_upgrade_advice_through_finalization(tmp_path, monkeypatch):
    harness = CodexHarness(env={"HOME": str(tmp_path)})
    monkeypatch.setattr(harness, "transcript", lambda ref: None)
    for line in (Path(__file__).parent / "fixtures" / "codex_unsupported_model.jsonl").read_text().splitlines():
        harness.parse_line(line)
    raw = RunOutcome(rc=1, summary=Summary(rc=1, vendor=harness.vendor_error(1)))
    result = finish_attempt(harness, lambda: raw, {})
    assert result.outcome.state == "failed"
    assert isinstance(result.outcome.classification, UnsupportedModel)
    assert result.outcome.classification.upgrade == "codex update"


@pytest.mark.parametrize("stage", ["execute", "export", "transcript", "cleanup", "persist"])
def test_answer_survives_finalization_failure(stage, tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})
    calls = []
    error = RuntimeError(stage)
    raw = RunOutcome(rc=0, summary=Summary(rc=0, text="whole answer", res={"ref": "ref"}))

    def execute():
        if stage == "execute":
            raise error
        return raw

    def export(env):
        calls.append("export")
        if stage == "export":
            raise error

    def transcript(ref):
        calls.append("transcript")
        if stage == "transcript":
            raise error

    def cleanup():
        calls.append("cleanup")
        if stage == "cleanup":
            raise error

    def persist(result):
        calls.append("persist")
        assert result.summary.text == "whole answer"
        if stage == "persist":
            raise error

    monkeypatch.setattr(harness, "export", export)
    monkeypatch.setattr(harness, "transcript", transcript)
    monkeypatch.setattr(harness, "cleanup", cleanup)
    result = finish_attempt(harness, execute, {}, answer=lambda: "whole answer", persist=persist)
    assert result.outcome.state == "done"
    assert result.summary.text == "whole answer"
    assert [(p.stage, p.error) for p in result.problems] == [(stage, error)]
    assert calls[-2:] == ["cleanup", "persist"]


def test_missing_answer_is_failed_and_cleanup_problems_accumulate(tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})

    def fail():
        message = "execution"
        raise RuntimeError(message)

    monkeypatch.setattr(harness, "cleanup", fail)
    result = finish_attempt(harness, fail, {})
    assert result.outcome.state == "failed"
    assert [p.stage for p in result.problems] == ["execute", "cleanup"]


def test_interruption_is_persisted_after_cleanup_then_propagated(tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})
    calls = []
    interruption = KeyboardInterrupt()

    def execute():
        raise interruption

    monkeypatch.setattr(harness, "cleanup", lambda: calls.append("cleanup"))
    with pytest.raises(KeyboardInterrupt) as caught:
        finish_attempt(harness, execute, {}, persist=lambda result: calls.append(result.outcome.state))
    assert caught.value is interruption
    assert calls == ["cleanup", "interrupted"]


def test_transcript_exists_and_failure_keeps_classification(tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})
    path = tmp_path / "transcript.jsonl"
    path.touch()
    monkeypatch.setattr(harness, "transcript", lambda ref: str(path))
    raw = RunOutcome(rc=1, summary=Summary(rc=1, text="partial", vendor="rate limit exceeded"))
    result = finish_attempt(harness, lambda: raw, {})
    assert result.outcome.reason == "rate_limited"
    assert result.transcript.path == str(path)
    assert result.raw is raw


@pytest.mark.parametrize("stage", ["summary", "export"])
def test_golden_final_answer_survives_real_run_postprocessing_failure(stage, tmp_path, monkeypatch):
    stream = (Path(__file__).parent / "golden" / "attempt_answer.jsonl").read_text()
    env = {"HOME": str(tmp_path), "PATH": str(tmp_path)}
    harness = ClaudeHarness(env=env)
    harness.evidence.ref = "vendor-session"
    harness.evidence.tokens = {"input_tokens": 12, "output_tokens": 4}
    harness.evidence.context = ContextUsage(tokens=12, peak_tokens=12, compactions=0)

    class Sink(NullSink):
        final_text = ""

        @override
        def feed(self, e):
            if isinstance(e, Msg) and e.final:
                self.final_text = e.text

    sink = Sink()
    error = ImportError("vendor unavailable")

    def fail(*args):
        raise error

    monkeypatch.setattr(harness, stage, fail)
    spec = LaunchSpec(
        argv=[sys.executable, "-c", "import sys; sys.stdin.read(); print(" + repr(stream) + ")"],
        cwd=str(tmp_path),
        env=env,
        stdin="brief",
    )
    result = finish_attempt(harness, lambda: run(harness, spec, 10, live=sink), env, answer=lambda: sink.final_text)
    assert result.outcome.state == "done"
    assert result.summary.text == "fake answer"
    assert result.problems[0].error is error
    assert result.problems[0].stage == stage
    assert result.raw is not None
    assert result.raw.rc == 0
    assert "fake answer" in result.raw.out
    if stage == "summary":
        assert result.raw.stream_tail
        assert result.summary.res["ref"] == harness.evidence.ref
        assert result.summary.res["tokens"] == harness.evidence.tokens
        assert result.summary.context == harness.evidence.context
        assert result.summary.res["ref"] == "vendor-session"
        assert result.summary.tail == result.raw.out


@pytest.mark.parametrize("rc", [0, 7])
def test_summary_failure_retains_execution_without_an_answer(rc, tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})
    harness.evidence.ref = "session"
    harness.evidence.tokens = {"input_tokens": 9}
    harness.evidence.error = "vendor diagnostic"
    error = RuntimeError("summary failed")

    def fail(*args):
        raise error

    monkeypatch.setattr(harness, "summary", fail)
    spec = LaunchSpec(
        argv=[sys.executable, "-c", f"import sys; print('raw output'); print('raw error', file=sys.stderr); sys.exit({rc})"],
        cwd=str(tmp_path),
        env={"HOME": str(tmp_path)},
        stdin="",
    )
    result = finish_attempt(harness, lambda: run(harness, spec, 10), {})
    assert result.outcome.state == "failed"
    assert result.raw is not None
    assert result.raw.rc == result.summary.rc == rc
    assert result.raw.out == result.summary.tail == "raw output\n"
    assert result.raw.err == result.summary.stderr == "raw error\n"
    assert result.summary.vendor == "vendor diagnostic"
    assert result.summary.res["ref"] == "session"
    assert result.summary.res["tokens"] == {"input_tokens": 9}
    assert result.problems[0].stage == "summary"
    assert result.problems[0].error is error


def test_cancellation_and_cleanup_failure_both_propagate_after_persistence(tmp_path, monkeypatch):
    harness = ClaudeHarness(env={"HOME": str(tmp_path)})
    cancellation = KeyboardInterrupt()
    cleanup_error = OSError("cleanup")
    saved = []

    def execute():
        raise cancellation

    def cleanup():
        raise cleanup_error

    monkeypatch.setattr(harness, "cleanup", cleanup)
    with pytest.RaisesGroup(KeyboardInterrupt, OSError) as caught:
        finish_attempt(harness, execute, {}, persist=saved.append)
    assert caught.value.exceptions == (cancellation, cleanup_error)
    assert saved[0].outcome.state == "interrupted"
    assert saved[0].problems[0].error is cleanup_error


def test_refused_summary_classifies_even_when_the_harness_asked_for_no_check() -> None:
    raw = RunOutcome(rc=0, summary=Summary(rc=0, text="No.", check=False, refusal="bio"))
    result = attempt_outcome(raw)
    assert (result.state, result.reason, result.detail) == ("failed", "refused", "bio")
    watched = RunOutcome(rc=0, watch=Stop(why="credit", msg="spent"), summary=Summary(rc=0, check=False, refusal="bio"))
    assert attempt_outcome(watched).reason == "credit_exhausted"
