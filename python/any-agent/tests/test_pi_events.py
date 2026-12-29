import json
import time
from dataclasses import replace
from pathlib import Path
from unittest import mock

import pytest

from any_agent import AttemptOutcome, PiAccess, PiHarness, RunOutcome, attempt_outcome
from any_agent import events as ev
from any_agent.activity import Timeline
from any_agent.classify import classify
from any_agent.command import CommandReason
from any_agent.context import ContextUsage
from any_agent.protocol import Harness, LaunchInputs, Summary

GOLD = Path(__file__).parent / "golden"


def feed(h, kind, **fields):
    return h.parse_line(json.dumps({"type": kind, **fields}))


def inputs(**kw):
    return LaunchInputs(exe="pi", cwd="/work", model="openai/gpt-4o-mini", effort="off", prompt="OK", env={}, **kw)


@pytest.mark.parametrize(
    ("resume", "model", "effort"),
    [
        pytest.param(None, "", "", id="rest-166-0"),
        pytest.param(None, "m", "", id="rest-166-1"),
        pytest.param(None, "", "high", id="rest-166-2"),
        pytest.param("opaque-ref", "", "", id="rest-166-3"),
    ],
)
def test_native_defaults_and_system_pin(resume, model, effort):
    with mock.patch("any_agent.harnesses.pi.installed_version", return_value=None):
        spec = PiHarness(env={}).launch_spec(
            replace(
                inputs(access_policy=PiAccess(), system="pin\ntext", session="fresh", resume=resume),
                model=model,
                effort=effort,
            )
        )
    assert ("--model" in spec.argv, "--thinking" in spec.argv) == (bool(model), bool(effort))
    assert "--no-approve" in spec.argv
    assert spec.argv[spec.argv.index("--append-system-prompt") + 1] == "pin\ntext"
    flag = "--session" if resume else "--session-id"
    assert spec.argv[spec.argv.index(flag) + 1] == (resume or "fresh")
    assert spec.stdin == "OK"


def test_launch_requires_explicit_unsandboxed_access_and_resume_is_explicit():
    h: Harness = PiHarness(env={})
    with pytest.raises(ValueError, match="no built-in sandbox"):
        h.launch_spec(inputs())
    with mock.patch("any_agent.harnesses.pi.installed_version", return_value="1.12.0"):
        spec = h.launch_spec(inputs(access_policy=PiAccess(), resume="session-1"))
    assert spec.argv == [
        "pi",
        "--mode",
        "json",
        "-p",
        "--no-approve",
        "--no-extensions",
        "--no-mcp",
        "--no-skills",
        "--no-prompt-templates",
        "--no-themes",
        "--tools",
        "read,grep,find,ls",
        "--model",
        "openai/gpt-4o-mini",
        "--thinking",
        "off",
        "--session",
        "session-1",
    ]
    assert (spec.stdin, spec.cwd, spec.env) == ("OK", "/work", {})
    assert h.evidence.harness_version == "1.12.0"
    assert not PiHarness(env={}).supported()


@pytest.mark.parametrize("fields", [{"sandbox": "read-only"}, {"sealed": True}, {"access": ["--foo"]}, {"read_roots": ("/x",)}])
def test_constrained_or_unimplemented_launch_choices_are_refused(fields):
    with pytest.raises(ValueError):
        PiHarness(env={}).launch_spec(inputs(access_policy=PiAccess(), **fields))


def test_write_tools_and_project_trust_are_deliberate():
    with mock.patch("any_agent.harnesses.pi.installed_version", return_value=None):
        spec = PiHarness(env={}).launch_spec(inputs(access_policy=PiAccess(trust_project=True), write=True))
    assert "--approve" in spec.argv
    assert spec.argv[spec.argv.index("--tools") + 1] == "read,bash,edit,write,grep,find,ls"


def test_golden_messages_tools_usage_and_authoritative_settlement():
    h = PiHarness(env={})
    events = [event for line in (GOLD / "pi_session.jsonl").read_text().splitlines() for event in h.parse_line(line)]
    assert [type(e).__name__ for e in events] == ["Started", "Think", "Tokens", "Cmd", "CmdEnd", "TurnDone", "Msg", "Tokens", "TurnDone"]
    assert events[3] == ev.Cmd(id="b1", text="echo OK", cwd="/work")
    assert events[4] == ev.CmdEnd(id="b1", text="echo OK", exit=None, out="OK", secs=0.025)
    s = h.summary(0, "", "", None, False)
    assert (s.text, s.model, s.res["answered"], s.res["usage_incomplete"]) == ("OK", "openai/gpt-4o-mini", True, False)
    assert (s.res["requests"], s.res["turns"], s.res["tokens"]) == (2, 2, {"in": 37, "cached": 5, "cache_write": 2, "out": 7})
    assert s.cost == pytest.approx(0.003)
    assert len(h.evidence.steps) == 2


def test_turn_and_agent_end_do_not_establish_a_settled_answer():
    h = PiHarness(env={})
    message = {"role": "assistant", "timestamp": 1, "content": [{"type": "text", "text": "draft"}], "stopReason": "stop"}
    feed(h, "message_end", message=message)
    feed(h, "turn_end", message=message)
    feed(h, "agent_end", willRetry=True)
    s = h.summary(0, "", "", None, False)
    assert not s.stands
    assert not s.res["answered"]
    assert s.res["usage_incomplete"]
    assert s.vendor
    feed(h, "agent_settled", aborted=True)
    assert not h.summary(0, "", "", None, False).res["answered"]


def test_completed_usage_is_counted_once_without_collapsing_identical_requests():
    h = PiHarness(env={})
    for timestamp in (1, 1, 2):
        feed(h, "message_end", message={"role": "assistant", "timestamp": timestamp, "content": [], "usage": {"input": 2, "output": 1}})
    assert h.evidence.requests == 2
    assert h.evidence.tokens == {"in": 4, "cached": None, "cache_write": None, "out": 2}


def test_tool_call_ids_preserve_arguments_and_unknown_output():
    h = PiHarness(env={})
    feed(h, "tool_execution_start", toolCallId="r", toolName="read", args={"path": "a.py", "offset": 3})
    feed(h, "tool_execution_start", toolCallId="w", toolName="write", args={"path": "b.py"})
    done = feed(h, "tool_execution_end", toolCallId="r", result={})[0]
    assert isinstance(done, ev.ToolEnd)
    assert done.name == "read"
    assert done.out is None
    assert json.loads(done.arg) == {"path": "a.py", "offset": 3}


@pytest.mark.parametrize(
    "output,reason", [("Permission denied", CommandReason.DENIED), ("command not found", CommandReason.MISSING_TOOL), ("", None)]
)
def test_command_output_reaches_typed_reason_and_tail(output, reason):
    h = PiHarness(env={})
    timeline = Timeline(output_cap=4)
    feed(h, "tool_execution_start", toolCallId="b", toolName="bash", args={"command": "x"})
    event = feed(h, "tool_execution_end", toolCallId="b", result={"content": [{"type": "text", "text": output}]}, isError=bool(output))[0]
    activity = timeline.add(event, 1)[0]
    assert activity.reason == reason
    assert activity.output == output[-4:]
    assert activity.output_truncated == (len(output) > 4)


def test_error_recovery_and_unknown_events():
    h = PiHarness(env={})
    assert feed(h, "future") == [ev.Unknown(type="future")]
    assert all(h.parse_line(line) == [] for line in ("oops", "[]", "null"))
    events = feed(h, "message_end", message={"role": "assistant", "stopReason": "error", "errorMessage": "429 rate limit"})
    assert events == [ev.HarnessError(text="429 rate limit")]
    feed(h, "auto_retry_start", errorMessage="429", attempt=1, maxAttempts=2)
    feed(h, "auto_retry_end", success=True)
    assert h.vendor_error(0) == ""
    feed(h, "error", message="failed")
    assert h.summary(1, "", "stderr", None, False).vendor == "failed"


def test_transcripts_use_injected_store_without_reading_auth(tmp_path):
    store = tmp_path / "sessions"
    folder = store / "--work--"
    folder.mkdir(parents=True)
    transcript = folder / "time_session-1.jsonl"
    transcript.write_text('{"type":"session","id":"session-1"}\n')
    h = PiHarness(env={"PI_CODING_AGENT_SESSION_DIR": str(store)})
    assert h.transcript("session-1") == str(transcript)
    assert h.transcript(str(transcript)) == str(transcript)
    assert h.transcript("missing") is None
    assert h.transcript(None) is None
    assert h.login_probe(1)[0] is None


def test_real_missing_provider_capture_is_a_session_header_only():
    h = PiHarness(env={})
    lines = (GOLD / "pi_no_credentials.jsonl").read_text().splitlines()
    assert len(lines) == 1
    assert isinstance(h.parse_line(lines[0])[0], ev.Started)
    s = h.summary(1, "", "No API key found for openai.", None, False)
    assert not s.res["answered"]
    assert s.vendor == "No API key found for openai."


@pytest.mark.parametrize("code", [0, 2, 137])
def test_installed_pi_bash_structured_content_preserves_measured_exit(code):
    h = PiHarness(env={})
    feed(h, "tool_execution_start", toolCallId="b", toolName="bash", args={"command": "x"})
    event = feed(
        h,
        "tool_execution_end",
        toolCallId="b",
        toolName="bash",
        result={"content": [{"type": "text", "text": "short"}], "structuredContent": {"output": "full output", "exit_code": code}},
    )[0]
    assert isinstance(event, ev.CmdEnd)
    assert (event.exit, event.out) == (code, "full output")


def test_bash_text_only_exit_fallback_does_not_invent_status_from_is_error():
    h = PiHarness(env={})
    event = feed(
        h, "tool_execution_end", toolName="bash", result={"content": [{"type": "text", "text": "oops\nCommand exited with code 7"}]}
    )[0]
    assert isinstance(event, ev.CmdEnd)
    assert event.exit == 7


def test_partial_summary_keeps_usage_and_cost_after_timeout():
    h = PiHarness(env={})
    for line in (GOLD / "pi_session.jsonl").read_text().splitlines():
        h.parse_line(line)
    s = h.summary(-9, "", "killed", None, True)
    assert s.res["usage_incomplete"]
    assert not s.stands
    assert not s.res["answered"]
    assert s.res["requests"] == 2
    assert s.cost == pytest.approx(0.003)


def test_a_later_empty_assistant_reply_cannot_reuse_an_earlier_answer():
    h = PiHarness(env={})
    feed(h, "message_end", message={"role": "assistant", "timestamp": 1, "content": [{"type": "text", "text": "draft"}]})
    feed(h, "message_end", message={"role": "assistant", "timestamp": 2, "content": []})
    feed(h, "agent_settled", aborted=False)
    s = h.summary(0, "", "", None, False)
    assert s.text == ""
    assert not s.res["answered"]
    assert not s.stands


def told(h: PiHarness, *events: dict[str, object]) -> PiHarness:
    for event in events:
        h.parse_line(json.dumps(event))
    return h


def settled(h: PiHarness, rc: int = 0, stop: str | None = None) -> tuple[Summary, AttemptOutcome]:
    summary = h.summary(rc, "", "", stop, timed_out=False)
    return summary, attempt_outcome(RunOutcome(rc=rc, stop=stop, summary=summary), harness=h.kind)


def ended(**fields: object) -> dict[str, object]:
    message: dict[str, object] = {"role": "assistant", "content": [], **fields}
    return {"type": "message_end", "message": message}


SETTLED: dict[str, object] = {"type": "agent_settled", "aborted": False}
REFUSED_WORDS = "The model refused to complete the request"


@pytest.mark.parametrize("word", ["refusal", "sensitive", "content_filter"])
def test_error_stop_with_a_provider_refusal_word_is_refused(word: str) -> None:
    h = told(PiHarness(env={}), ended(stopReason="error", rawStopReason=word, errorMessage=REFUSED_WORDS), SETTLED)
    summary, result = settled(h)
    assert (summary.refusal, h.evidence.refusal) == (word, word)
    assert not summary.stands
    assert (result.state, result.reason, result.detail) == ("failed", "refused", word)


def test_error_stop_without_a_refusal_word_stays_a_failure() -> None:
    h = told(PiHarness(env={}), ended(stopReason="error", errorMessage="500 the model refused the connection"))
    summary, result = settled(h)
    assert summary.refusal == ""
    assert (result.state, result.reason) == ("failed", "vendor_blip")


def test_refusal_followed_by_an_answer_is_not_a_refusal() -> None:
    h = told(
        PiHarness(env={}),
        ended(stopReason="error", rawStopReason="refusal", errorMessage=REFUSED_WORDS),
        {"type": "auto_retry_start", "errorMessage": REFUSED_WORDS},
        ended(stopReason="stop", content=[{"type": "text", "text": "OK"}], timestamp=2),
        SETTLED,
    )
    summary, result = settled(h)
    assert summary.refusal == ""
    assert summary.stands
    assert result.state == "done"


def test_truncated_final_message_does_not_stand() -> None:
    h = told(PiHarness(env={}), ended(stopReason="length", content=[{"type": "text", "text": "half an answ"}]), SETTLED)
    summary, result = settled(h)
    assert not summary.stands
    assert summary.res["answered"] is False
    assert summary.refusal == ""
    assert (result.state, result.reason) == ("failed", "worker_failed")
    assert "length" in result.detail


def fed(h: PiHarness, kind: str, **fields: object) -> list[ev.HarnessEvent]:
    return h.parse_line(json.dumps({"type": kind, **fields}))


def reply(h: PiHarness, usage: dict[str, object]) -> list[ev.HarnessEvent]:
    return fed(h, "message_end", message={"role": "assistant", "content": [{"type": "text", "text": "a"}], "usage": usage})


def cost_of(h: PiHarness, rc: int = 0) -> float | None:
    return h.summary(rc, "", "", None, timed_out=False).cost


def test_unreported_cost_is_unknown_and_a_reported_zero_stays_zero() -> None:
    assert cost_of(PiHarness(env={}), rc=1) is None
    h = PiHarness(env={})
    reply(h, {"input": 1, "output": 1})
    assert cost_of(h) is None
    h = PiHarness(env={})
    reply(h, {"input": 1, "output": 1, "cost": {"input": 0, "output": 0, "total": 0}})
    cost = cost_of(h)
    assert cost == pytest.approx(0.0)
    assert isinstance(cost, float)


COMPACTED: dict[str, object] = {
    "summary": "Summary of conversation...",
    "firstKeptEntryId": "abc123",
    "tokensBefore": 150000,
    "estimatedTokensAfter": 32000,
    "usage": {"input": 10, "output": 5, "cost": {"total": 0.02}},
    "details": {},
}


def test_a_finished_compaction_is_counted_and_its_summary_cost_is_added() -> None:
    h = PiHarness(env={})
    reply(h, {"input": 100, "output": 1, "cost": {"total": 0.01}})
    assert fed(h, "compaction_start", reason="threshold") == []
    events = fed(h, "compaction_end", reason="threshold", result=COMPACTED, aborted=False, willRetry=False)
    assert events == [ContextUsage(tokens=100, peak_tokens=100, compactions=1)]
    fed(h, "compaction_end", reason="overflow", result=COMPACTED, aborted=False, willRetry=True)
    s = h.summary(0, "", "", None, timed_out=False)
    assert s.context == ContextUsage(tokens=100, peak_tokens=100, compactions=2)
    assert s.cost == pytest.approx(0.05)
    tokens = s.res["tokens"]
    assert isinstance(tokens, dict)
    assert (s.res["requests"], tokens["in"]) == (1, 100)


@pytest.mark.parametrize(
    "fields",
    [
        {"aborted": True, "result": COMPACTED},
        {"aborted": False},
        {"aborted": False, "willRetry": True, "errorMessage": "summarizer failed"},
    ],
)
def test_an_aborted_or_failed_compaction_is_not_counted(fields: dict[str, object]) -> None:
    h = PiHarness(env={})
    reply(h, {"input": 100, "output": 1})
    events = fed(h, "compaction_end", reason="threshold", **fields)
    assert not any(isinstance(x, ev.Unknown | ContextUsage) for x in events)
    s = h.summary(0, "", "", None, timed_out=False)
    assert s.context == ContextUsage(tokens=100, peak_tokens=100)
    assert s.cost is None
    assert h.evidence.error == ""


@pytest.mark.parametrize(
    "kind",
    [
        "compaction_start",
        "queue_update",
        "entry_appended",
        "session_info_changed",
        "thinking_level_changed",
        "summarization_retry_scheduled",
        "summarization_retry_attempt_start",
        "summarization_retry_finished",
        "bash_execution_update",
    ],
)
def test_known_lifecycle_events_are_not_unknown(kind: str) -> None:
    assert fed(PiHarness(env={}), kind) == []


def test_auto_retry_is_a_reconnect_and_its_outcome_settles_the_error() -> None:
    h = PiHarness(env={})
    start = fed(h, "auto_retry_start", attempt=1, maxAttempts=3, delayMs=2000, errorMessage="529 overloaded")
    assert start == [ev.Reconnecting(n=1, of=3, text="529 overloaded")]
    assert (h.vendor_error(1), h.vendor_error(0)) == ("529 overloaded", "")
    assert fed(h, "auto_retry_end", success=True, attempt=2) == []
    assert h.vendor_error(1) == ""
    assert fed(h, "auto_retry_end", success=False, attempt=3, finalError="529 overloaded") == [ev.HarnessError(text="529 overloaded")]
    assert fed(h, "auto_retry_start", errorMessage="x") == [ev.Reconnecting(n=0, of=0, text="x")]


NO_KEY = "No API key found for openai.\n\nUse /login to log into a provider via OAuth or API key. See:\n  /x/docs/providers.md\n"


def why(stderr: str, harness: str) -> str | None:
    result = classify(1, "", stderr, harness=harness)
    return result.reason if result else None


def test_a_missing_provider_key_is_logged_out_for_pi_only() -> None:
    h = PiHarness(env={})
    h.parse_line((GOLD / "pi_no_credentials.jsonl").read_text().splitlines()[0])
    s = h.summary(1, "", NO_KEY, None, timed_out=False)
    result = classify(s.rc, s.vendor, s.stderr, timed_out=False, work_seen=s.work, structured={}, harness="pi")
    assert result is not None
    assert (result.reason, result.exhaustion) == ("logged_out", "none")
    assert why("No API key found for anthropic.", "pi") == "logged_out"
    assert why("No API key found for openai.", "codex") == "worker_failed"
    assert why("No API key found", "pi") == "worker_failed"


def test_a_stated_reset_on_a_usage_limit_is_an_exhausted_window() -> None:
    before = time.time()
    h = PiHarness(env={})
    fed(
        h,
        "message_end",
        message={
            "role": "assistant",
            "stopReason": "error",
            "errorMessage": "You have hit your usage limit. Try again in 3 hours 12 minutes.",
        },
    )
    s = h.summary(0, "", "", None, timed_out=False)
    assert [(x.window, x.exhausted) for x in s.rate_limits] == [(None, True)]
    assert before - 2 <= (s.rate_limits[0].resets_at or 0) - 11520 <= time.time() + 2
    result = classify(s.rc, s.vendor, s.stderr, timed_out=False, work_seen=s.work, structured={}, harness="pi", rate_limits=s.rate_limits)
    assert result is not None
    assert (result.reason, result.exhaustion) == ("rate_limited", "window_exhausted")
    h = PiHarness(env={})
    fed(h, "message_end", message={"role": "assistant", "stopReason": "error", "errorMessage": "429 rate limit, try again in 20s"})
    assert h.summary(0, "", "", None, timed_out=False).rate_limits == ()


def test_a_refused_run_with_no_reported_cost_has_unknown_cost() -> None:
    summary, result = settled(
        told(PiHarness(env={}), ended(stopReason="error", rawStopReason="refusal", errorMessage=REFUSED_WORDS), SETTLED)
    )
    assert summary.cost is None
    assert not summary.rate_limits
    assert (result.state, result.reason, result.detail) == ("failed", "refused", "refusal")


def compaction(**result: object) -> dict[str, object]:
    return {"type": "compaction_end", "reason": "threshold", "aborted": False, "willRetry": False, "result": result}


TRUNCATED = ended(stopReason="length", content=[{"type": "text", "text": "half an answ"}])


def test_a_truncated_final_message_after_a_compaction_keeps_both_facts() -> None:
    h = told(PiHarness(env={}), compaction(summary="s", usage={"cost": {"total": 0.25}}), TRUNCATED, SETTLED)
    summary, result = settled(h)
    assert summary.context is not None
    assert summary.context.compactions == 1
    assert summary.cost == pytest.approx(0.25)
    assert not summary.stands
    assert (result.state, result.reason) == ("failed", "worker_failed")


def test_a_compaction_after_a_truncated_final_message_still_does_not_stand() -> None:
    summary, _ = settled(told(PiHarness(env={}), TRUNCATED, compaction(summary="s"), SETTLED))
    assert summary.context is not None
    assert summary.context.compactions == 1
    assert summary.cost is None
    assert not summary.stands


def test_a_caller_stop_outranks_a_refusal_seen_before_it() -> None:
    h = told(PiHarness(env={}), ended(stopReason="error", rawStopReason="refusal", errorMessage=REFUSED_WORDS))
    summary, result = settled(h, rc=-9, stop="caller")
    assert summary.refusal == "refusal"
    assert (result.state, result.reason) == ("stopped", "caller")
