import dataclasses
import json
import stat
import tempfile
from pathlib import Path
from unittest import mock

import pytest
from stream_proc import Captured

from any_agent import AttemptOutcome, CodexHarness, OpenCodeHarness, Outcome, PiHarness, RunOutcome, attempt_outcome
from any_agent import events as ev
from any_agent._json import Json, obj
from any_agent.harnesses.claude import ClaudeHarness, stream_usage, tokens_of
from any_agent.hold import CAPABILITIES, PARK_TOOL, Support, capability, parked
from any_agent.protocol import LaunchInputs, Summary

HERE = Path(__file__).resolve().parent


@pytest.mark.parametrize("status", ["rejected", "allowed", "allowed_warning", "unknown"])
def test_rate_limit_evidence_reaches_attempt_without_vendor_secrets(status):
    harness = ClaudeHarness(env={})
    secret = "synthetic-private-value"
    line = json.dumps(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {"status": status, "rateLimitType": "five_hour", "resetsAt": 1800000000, "secret": secret},
        }
    )
    assert harness.parse_line(line) == []
    summary = harness.summary(1, line, "", None, False)
    result = attempt_outcome(RunOutcome(rc=1, summary=summary))
    assert result.classification is not None
    assert result.classification.exhaustion == ("window_exhausted" if status == "rejected" else "none")
    assert summary.rate_limits[0].window == "five_hour"
    assert summary.rate_limits[0].resets_at == 1800000000.0
    assert secret not in repr(summary) + repr(result) + repr(harness.evidence)


@pytest.mark.parametrize("reset", [None, "synthetic-private-value", True, float("inf")])
def test_unknown_rate_limit_fields_are_not_retained(reset):
    harness = ClaudeHarness(env={})
    harness.parse_line(
        json.dumps(
            {
                "type": "rate_limit_event",
                "rate_limit_info": {
                    "status": "synthetic-private-value",
                    "rateLimitType": "synthetic-private-value",
                    "resetsAt": reset,
                },
            }
        )
    )
    summary = harness.summary(1, "", "", None, False)
    assert summary.rate_limits[0].window is None
    assert summary.rate_limits[0].resets_at is None
    assert "synthetic-private-value" not in repr(summary) + repr(harness.evidence)


@pytest.mark.parametrize(
    ("info", "on_credits", "used"),
    [
        pytest.param({}, False, None, id="rest-020-0"),
        pytest.param({"isUsingOverage": False, "overageInUse": True}, True, None, id="rest-020-3"),
        pytest.param({"isUsingOverage": 1, "overageInUse": 1}, False, None, id="rest-020-6"),
        pytest.param({"overageInUse": "synthetic-private-value"}, False, None, id="rest-020-7"),
        pytest.param({"utilization": 0}, False, 0.0, id="rest-020-8"),
        pytest.param({"utilization": 0.42}, False, 0.42, id="rest-020-9"),
        pytest.param({"utilization": 1.5}, False, None, id="rest-020-11"),
        pytest.param({"utilization": -0.1}, False, None, id="rest-020-12"),
        pytest.param({"utilization": "0.42"}, False, None, id="rest-020-13"),
        pytest.param({"utilization": float("nan")}, False, None, id="rest-020-14"),
        pytest.param({"isUsingOverage": True, "utilization": 0.97}, True, 0.97, id="rest-020-17"),
    ],
)
def test_rate_limit_event_reports_credit_billing_and_window_share(info: dict[str, object], *, on_credits: bool, used: float | None) -> None:
    harness = ClaudeHarness(env={})
    line = json.dumps({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", **info}})
    harness.parse_line(line)
    limit = harness.summary(0, line, "", None, timed_out=False).rate_limits[0]
    assert (limit.on_credits, limit.used) == (on_credits, used)
    assert used is None or isinstance(limit.used, float)
    assert not limit.exhausted
    assert "synthetic-private-value" not in repr(limit)


def test_login_diagnostic_discards_raw_output(caplog):
    raw = "sk-test-FAKE123"
    with (
        mock.patch("any_agent.harnesses.claude.find") as find,
        mock.patch("any_agent.harnesses.claude.stream_proc.capture", return_value=Captured(1, raw.encode(), b"", 0, False)),
    ):
        find.return_value.path = Path("/fake/claude")
        result = ClaudeHarness(env={}).login_probe(5)
        assert result == (None, "claude login status unverified")
        assert raw not in repr(result) + caplog.text


@pytest.mark.parametrize(
    ("fields", "cost"),
    [({}, None), ({"total_cost_usd": None}, None), ({"total_cost_usd": 0.0}, 0.0), ({"total_cost_usd": 0.25}, 0.25)],
)
def test_cost_preserves_absence_and_measured_zero(fields, cost):
    harness = ClaudeHarness(env={})
    assert harness.summary(1, "", "", None, False).cost is None
    harness.parse_line(json.dumps({"type": "result", "result": "done", **fields}))
    summary = harness.summary(0, "", "", None, False)
    assert summary.cost == cost
    assert summary.res["cost"] == cost


def stream(name):
    h = ClaudeHarness(env={})
    return h, [h.parse_line(x) for x in (HERE / "golden" / f"claude_{name}.jsonl").read_text().splitlines()]


def kinds(per_line):
    return [[type(e).__name__ for e in evs] for evs in per_line]


class TestStream:
    def test_a_session_becomes_one_event_per_fact(self):
        _h, pl = stream("session")
        assert kinds(pl) == [
            [],
            [],
            ["Msg", "Cmd", "Tool", "Cmd", "Tokens"],
            ["CmdEnd", "ToolEnd", "CmdEnd"],
            ["Think", "Msg", "Tokens"],
            ["TurnDone", "Denied"],
            [],
        ]
        text, cmd, tool, _push, tokens = pl[2]
        assert (text.final, cmd.id, cmd.text, cmd.cwd, tool.name, tool.arg) == (False, "tu1", "ls", "/w", "edit", "x.py")
        assert (tokens.in_, tokens.cached, tokens.out, tokens.cache_write) == (55, 40, 2, 5)
        end, tend, pend = pl[3]
        assert (end.id, end.exit, end.out, tend.out, pend.exit) == ("tu1", None, "a b", "ok", 1)
        assert pl[4][1].final
        assert pl[5][1] == ev.Denied(tool="Bash", input={"command": "git push"}, reason="the CLI's permission check refused the call")

    def test_evidence_holds_what_the_stream_established(self):
        h, _ = stream("session")
        e = h.evidence
        assert e.context is not None
        assert (e.work, e.last, e.turns, obj(e.final)["session_id"], e.context.tokens, len(e.steps), e.denials[0].tool) == (
            True,
            "all done",
            2,
            "sess-1",
            65,
            2,
            "Bash",
        )
        assert obj(e.final)["result"] == "all done"

    def test_the_summary_of_a_done_run(self):
        h, _ = stream("session")
        s = h.summary(0, "", "", "answer", False)
        assert (s.text, s.rc, s.check, s.vendor, s.cost, s.warnings, s.work) == ("all done", 0, False, "", 0.25, [], True)
        assert s.context is not None
        assert (s.res["ref"], s.res["tokens"], s.res["turns"], s.context.tokens) == (
            "sess-1",
            {"in": 120, "cached": 100, "out": 9},
            2,
            65,
        )
        acct = obj(s.res["acct"])
        assert (acct["cost_usd"], acct["ttl_s"]) == (0.25, 3600)

    def test_an_api_error_result_is_the_clis_words(self):
        h, _ = stream("api_error")
        s = h.summary(1, "", "boom", None, False)
        assert (s.rc, s.check, s.vendor, s.stderr) == (1, True, "API Error: 429 rate limit exceeded", "boom")
        assert h.vendor_error(1) == s.vendor

    def test_the_models_own_words_are_not_the_vendors(self):
        for j in (
            {"is_error": True, "result": "I added rate limit handling; quota tests fail with 429"},
            {"is_error": False, "result": "API Error: shown by the task itself"},
        ):
            h = ClaudeHarness(env={})
            h.parse_line(json.dumps(dict(j, type="result")))
            assert h.vendor_error(1) == ""

    def test_no_result_event_folds_the_requests_and_a_final_message_is_the_answer(self):
        h = ClaudeHarness(env={})
        for line in (HERE / "golden" / "claude_session.jsonl").read_text().splitlines()[:5]:
            h.parse_line(line)
        s = h.summary(-9, "", "", "answer", False)
        assert (s.text, s.rc, s.warnings, s.res["tokens"]) == (
            "all done",
            0,
            ["answer_done_process_alive"],
            {"in": 120, "cached": 100, "out": 9},
        )
        assert stream_usage([{"input_tokens": 1, "output_tokens": 2}, {"input_tokens": 3, "cache_read_input_tokens": 9}]) == {
            "input_tokens": 4,
            "cache_read_input_tokens": 9,
            "cache_creation_input_tokens": 0,
            "output_tokens": 2,
        }
        assert (stream_usage([]), tokens_of({})) == ({}, None)

    def test_an_answer_then_a_dropped_connection_is_done_with_a_note(self):
        h, _ = stream("session")
        assert h.summary(1, "", "error sending request for url", None, False).warnings == ["net_after_answer"]

    def test_a_line_that_is_not_json_or_an_object_yields_nothing(self):
        assert [ClaudeHarness(env={}).parse_line(x) for x in ("", "oops", "[1]")] == ([[]] * 3)

    def test_an_unknown_event_is_named_never_quoted(self):
        assert ClaudeHarness(env={}).parse_line(json.dumps({"type": "weird", "payload": "secret"})) == [ev.Unknown(type="weird")]


INPUTS = LaunchInputs(
    exe="/bin/claude",
    cwd="/w",
    model="m",
    effort="high",
    prompt="brief",
    env={"A": "1"},
    session="12345678-1234-5678-1234-567812345678",
    system="rules",
    settings="{}",
)


class TestWorld:
    def test_a_fresh_read_only_launch(self):
        s = ClaudeHarness(env={}).launch_spec(INPUTS)
        assert s.argv[:11] == [
            "/bin/claude",
            "-p",
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            "m",
            "--effort",
            "high",
            "--session-id",
            "12345678-1234-5678-1234-567812345678",
        ]
        assert s.argv[s.argv.index("--tools") + 1] == "Read,Glob,Grep,Bash"
        assert (s.stdin, s.cwd, s.env, "--max-budget-usd" in s.argv, "--json-schema" in s.argv) == ("brief", "/w", {"A": "1"}, False, False)

    def test_a_resumed_write_launch_with_a_schema(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "s.json").write_text('{"type": "object"}')
            h = ClaudeHarness(env={})
            s = h.launch_spec(dataclasses.replace(INPUTS, write=True, resume="old", schema=str(Path(d) / "s.json")))
        assert s.argv[s.argv.index("--resume") + 1] == "old"
        assert "--session-id" not in s.argv
        assert (s.argv[s.argv.index("--tools") + 1], "--max-budget-usd" in s.argv, s.argv[-1]) == (
            "Read,Glob,Grep,Edit,Write,Bash",
            False,
            '{"type": "object"}',
        )
        assert h.evidence.ref == "old"

    def test_the_transcript_is_the_session_file(self):
        day = Path.home() / ".claude" / "projects" / "-w"
        day.mkdir(parents=True)
        (day / "sess-1.jsonl").write_text("{}\n")
        h = ClaudeHarness(env={})
        assert (h.transcript("sess-1"), h.transcript("zzz"), h.transcript(None)) == (str(day / "sess-1.jsonl"), None, None)

    def test_the_transcript_follows_a_separate_login_folder(self):
        with tempfile.TemporaryDirectory() as d:
            day = Path(d) / "projects" / "-w"
            day.mkdir(parents=True)
            (day / "sess-2.jsonl").write_text("{}\n")
            h = ClaudeHarness(env={"CLAUDE_CONFIG_DIR": d})
            assert (h.transcript("sess-2"), h.transcript("zzz")) == (str(day / "sess-2.jsonl"), None)

    def test_the_login_probe_reads_auth_status(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "claude"
            exe.write_text("#!/bin/sh\necho '{\"loggedIn\": '$FAKE_IN'}'\n")
            exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
            assert ClaudeHarness(env={"PATH": d, "FAKE_IN": "true"}).login_probe(5)[0]
            assert not ClaudeHarness(env={"PATH": d, "FAKE_IN": "false"}).login_probe(5)[0]
            assert ClaudeHarness(env={"PATH": "/nonexistent"}).login_probe(5)[0] is None


def told(h: ClaudeHarness, *events: dict[str, Json]) -> ClaudeHarness:
    for event in events:
        h.parse_line(json.dumps(event))
    return h


def settled(h: ClaudeHarness, rc: int = 0) -> tuple[Summary, AttemptOutcome]:
    summary = h.summary(rc, "", "", None, timed_out=False)
    return summary, attempt_outcome(RunOutcome(rc=rc, summary=summary), harness=h.kind)


def claude_result(**fields: Json) -> dict[str, Json]:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "num_turns": 1,
        "result": "I can't help with that.",
        "stop_reason": "end_turn",
        "total_cost_usd": 0.01,
        "session_id": "s1",
        **fields,
    }


def refusal_event(subtype: str, **fields: Json) -> dict[str, Json]:
    return {"type": "system", "subtype": subtype, "api_refusal_category": "cyber", "api_refusal_explanation": "policy", **fields}


def assistant(ident: str, stop_reason: str, words: str) -> dict[str, Json]:
    message: dict[str, Json] = {"id": ident, "model": "claude-x", "stop_reason": stop_reason, "content": [{"type": "text", "text": words}]}
    return {"type": "assistant", "message": message}


def test_result_stop_reason_refusal_is_refused_though_the_subtype_is_success() -> None:
    h = told(ClaudeHarness(env={}), claude_result(stop_reason="refusal"))
    summary, result = settled(h)
    assert (summary.refusal, h.evidence.refusal) == ("refusal", "refusal")
    assert (result.state, result.reason, result.detail) == ("failed", "refused", "refusal")
    assert result.classification == Outcome("refused", "refusal", "harness")


def test_refusal_without_fallback_carries_the_api_category() -> None:
    h = told(ClaudeHarness(env={}), refusal_event("model_refusal_no_fallback"), claude_result(stop_reason="refusal"))
    summary, result = settled(h)
    assert summary.refusal == "cyber"
    assert (result.state, result.reason, result.detail) == ("failed", "refused", "cyber")


def test_refusal_event_alone_stands_when_no_result_arrives() -> None:
    h = told(ClaudeHarness(env={}), refusal_event("model_refusal_no_fallback"))
    summary, result = settled(h, rc=1)
    assert summary.refusal == "cyber"
    assert result.reason == "refused"


def test_assistant_message_refusal_is_refused() -> None:
    h = told(ClaudeHarness(env={}), assistant("m1", "refusal", "No."))
    summary, result = settled(h, rc=1)
    assert summary.refusal == "refusal"
    assert result.reason == "refused"


def test_fallback_that_then_answered_is_not_a_refusal() -> None:
    retried = refusal_event("model_refusal_fallback", direction="retry", retracted_message_uuids=["u1"])
    h = told(ClaudeHarness(env={}), retried, assistant("m2", "end_turn", "Done."), claude_result(result="Done."))
    summary, result = settled(h)
    assert summary.refusal == ""
    assert (result.state, result.reason) == ("done", "")


def test_fallback_that_refused_again_keeps_the_category() -> None:
    h = told(ClaudeHarness(env={}), refusal_event("model_refusal_fallback", direction="retry"), claude_result(stop_reason="refusal"))
    summary, result = settled(h)
    assert summary.refusal == "cyber"
    assert result.reason == "refused"


def test_answer_text_never_decides_a_refusal() -> None:
    h = told(ClaudeHarness(env={}), claude_result(result="refusal: I refuse, content-filter, stop_reason refusal"))
    summary, result = settled(h)
    assert summary.refusal == ""
    assert result.state == "done"


def test_budget_result_is_budget_and_keeps_its_errors() -> None:
    raw = claude_result(subtype="error_max_budget_usd", is_error=True, errors=["Reached maximum budget ($0.5)"], stop_reason=None)
    del raw["result"]
    h = told(ClaudeHarness(env={}), raw)
    summary, result = settled(h, rc=1)
    assert summary.text == "Reached maximum budget ($0.5)"
    assert (result.state, result.reason, result.detail) == ("failed", "budget", "Reached maximum budget ($0.5)")
    assert result.classification is not None
    assert result.classification.source == "harness"


_HARNESSES = {"claude": ClaudeHarness, "codex": CodexHarness, "opencode": OpenCodeHarness, "pi": PiHarness}


def feed_hold(name: str) -> tuple[ClaudeHarness, list[ev.HarnessEvent]]:
    h = ClaudeHarness(env={})
    out: list[ev.HarnessEvent] = []
    for ln in (HERE / "golden" / name).read_text().splitlines():
        out += h.parse_line(ln)
    return h, out


def test_every_harness_answers_both_questions_explicitly() -> None:
    assert set(CAPABILITIES) == set(_HARNESSES)
    for kind, cap in CAPABILITIES.items():
        assert cap.kind == kind
        assert isinstance(cap.park, Support)
        assert isinstance(cap.resume, Support)
        assert cap.evidence


def test_an_unprobed_harness_is_unknown_not_guessed() -> None:
    cap = capability("future-cli")
    assert (cap.park, cap.resume) == (Support.UNKNOWN, Support.UNKNOWN)


def test_only_a_proven_park_signal_claims_support() -> None:
    assert [k for k, c in CAPABILITIES.items() if c.park is Support.SUPPORTED] == ["claude"]
    assert capability("codex").park is Support.UNKNOWN
    assert capability("pi").park is Support.UNSUPPORTED


def test_parked_claude_stream_yields_the_question_and_the_session() -> None:
    h, events = feed_hold("claude_2_1_358_hold_parked.synthetic.jsonl")
    assert any(isinstance(e, ev.Tool) and e.name == PARK_TOOL for e in events)
    s = h.summary(0, "", "", None, timed_out=False)
    assert s.harness_version == "2.1.358"
    hold = parked(h, str(s.res["ref"]))
    assert hold is not None
    assert (hold.kind, hold.ref, hold.tool) == ("claude", "s-hold", PARK_TOOL)
    questions = obj(hold.question)["questions"]
    assert "Which database?" in json.dumps(questions)


def test_resume_with_the_answer_continues_the_same_session() -> None:
    h, _ = feed_hold("claude_2_1_358_hold_parked.synthetic.jsonl")
    hold = parked(h, "s-hold")
    assert hold is not None
    base = LaunchInputs(exe="claude", cwd="/w", model="", effort="", prompt="start", env={}, session="")
    inp = hold.resume_inputs(base, "sqlite")
    assert (inp.resume, inp.prompt) == ("s-hold", "sqlite")
    argv = ClaudeHarness(env={}).launch_spec(inp).argv
    assert argv[argv.index("--resume") + 1] == "s-hold"
    r, _ = feed_hold("claude_2_1_358_hold_resumed.synthetic.jsonl")
    s = r.summary(0, "", "", None, timed_out=False)
    assert (s.res["ref"], s.res["answered"], s.text) == ("s-hold", True, "Using sqlite.")
    assert parked(r, "s-hold") is None


@pytest.mark.parametrize("kind", ["codex", "opencode", "pi"])
def test_unproven_harnesses_never_report_a_hold(kind: str) -> None:
    h = ClaudeHarness(env={})
    h.kind = kind
    h.evidence.denials.append(ev.Denied(tool=PARK_TOOL, input={}))
    assert parked(h, "x") is None


def _assistant(mid: str, out: int, block: dict[str, object]) -> str:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 0, "output_tokens": out}
    return json.dumps({"type": "assistant", "message": {"id": mid, "role": "assistant", "model": "m", "content": [block], "usage": usage}})


def test_later_usage_snapshots_of_one_message_count_live_in_the_summary_and_agree_with_the_result() -> None:
    harness = ClaudeHarness(env={})
    lines = [
        _assistant("m1", 2, {"type": "text", "text": "hi"}),
        _assistant("m1", 250, {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}),
        _assistant("m2", 40, {"type": "text", "text": "done"}),
        _assistant("m2", 60, {"type": "text", "text": "done."}),
    ]
    seen = [e for line in lines for e in harness.parse_line(line) if isinstance(e, ev.Tokens)]
    assert sum(t.out or 0 for t in seen) == 250 + 60, "live output tokens are the latest count per message"
    assert sum(t.in_ or 0 for t in seen) == 2 * 110, "input is counted once per message"
    assert stream_usage(harness.evidence.steps)["output_tokens"] == 310
    assert harness.evidence.requests == 2
    final_usage: dict[str, Json] = {
        "input_tokens": 20,
        "cache_read_input_tokens": 200,
        "cache_creation_input_tokens": 0,
        "output_tokens": 310,
    }
    result: dict[str, Json] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": "done.",
        "session_id": "s",
        "usage": final_usage,
    }
    harness.parse_line(json.dumps(result))
    summary = harness.summary(0, "", "", None, timed_out=False)
    assert summary.res["tokens"] == tokens_of(final_usage), "the final outcome and the live events agree"
