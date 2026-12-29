import json

import pytest

from any_agent import ContextUsage, Summary
from any_agent import events as ev
from any_agent.harnesses.claude import ClaudeHarness
from any_agent.harnesses.codex import CodexHarness
from any_agent.harnesses.opencode import OpenCodeHarness
from any_agent.harnesses.pi import PiHarness


def send(harness, row):
    return harness.parse_line(json.dumps(row))


def codex_count(current, total):
    return {
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "last_token_usage": {"input_tokens": current, "output_tokens": 8},
                "total_token_usage": {"input_tokens": total, "output_tokens": total // 10},
                "model_context_window": 475000,
            },
        },
    }


def test_codex_latest_peak_window_and_paired_compaction_are_live_and_final():
    h = CodexHarness(env={})
    send(h, codex_count(249000, 249000))
    send(h, {"type": "compacted", "payload": {"message": ""}})
    send(h, {"type": "event_msg", "payload": {"type": "context_compacted"}})
    events = send(h, codex_count(42000, 291000))
    expected = ContextUsage(tokens=42000, peak_tokens=249000, window_tokens=475000, compactions=1)
    assert h.evidence.context == expected
    assert next(e for e in events if isinstance(e, ev.Tokens)).context == expected
    assert h.summary(-15, "", "", None, True).context == expected
    send(h, {"type": "event_msg", "payload": {"type": "context_compacted"}})
    send(h, {"type": "compacted", "payload": {"message": ""}})
    assert h.evidence.context.compactions == 2


def test_claude_cached_input_boundary_and_reported_window():
    h = ClaudeHarness(env={})
    for ident, fresh, cached in [("a", 1000, 248000), ("a", 1000, 248000), ("b", 2000, 40000)]:
        send(
            h,
            {
                "type": "assistant",
                "message": {
                    "id": ident,
                    "model": "reported-model",
                    "content": [],
                    "usage": {
                        "input_tokens": fresh,
                        "cache_read_input_tokens": cached,
                        "cache_creation_input_tokens": 500,
                    },
                },
            },
        )
    boundary = {
        "type": "system",
        "subtype": "compact_boundary",
        "uuid": "boundary-1",
        "compactMetadata": {"trigger": "auto", "preTokens": 249500},
    }
    send(h, boundary)
    send(h, boundary)
    send(h, {"type": "result", "modelUsage": {"reported-model": {"contextWindow": 475000}}})
    assert h.summary(0, "", "", None, False).context == ContextUsage(
        tokens=42500,
        peak_tokens=249500,
        window_tokens=475000,
        compactions=1,
    )


@pytest.mark.parametrize("kind", ["claude", "opencode", "pi"])
def test_other_harnesses_keep_unknown_window_and_compactions(kind):
    if kind == "claude":
        h = ClaudeHarness(env={})
        row = {
            "type": "assistant",
            "message": {
                "id": "a",
                "content": [],
                "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "cache_creation_input_tokens": 5},
            },
        }
    elif kind == "opencode":
        h = OpenCodeHarness(env={})
        row = {
            "type": "step_finish",
            "part": {"type": "step-finish", "reason": "stop", "tokens": {"input": 100, "cache": {"read": 20, "write": 5}}},
        }
    else:
        h = PiHarness(env={})
        row = {
            "type": "message_end",
            "message": {"role": "assistant", "timestamp": 1, "usage": {"input": 100, "cacheRead": 20, "cacheWrite": 5}},
        }
    events = send(h, row)
    expected = ContextUsage(tokens=125, peak_tokens=125, compactions=0 if kind == "claude" else None)
    assert h.evidence.context == expected
    tokens = next(e.usage if isinstance(e, ev.TurnDone) else e for e in events if isinstance(e, (ev.Tokens, ev.TurnDone)))
    assert tokens is not None
    assert tokens.context == expected
    assert h.summary(-15, "", "", None, True).context == expected


def test_no_report_is_unknown():
    assert Summary().context is None
    for cls in (ClaudeHarness, CodexHarness, OpenCodeHarness, PiHarness):
        h = cls(env={})
        assert h.evidence.context is None
        assert h.summary(-15, "", "", None, True).context is None


def test_claude_result_window_never_turns_aggregate_usage_into_latest_context():
    h = ClaudeHarness(env={})
    events = send(h, {"type": "result", "usage": {"input_tokens": 900000}, "modelUsage": {"reported-model": {"contextWindow": 475000}}})
    expected = ContextUsage(window_tokens=475000)
    assert expected in events
    assert h.summary(0, "", "", None, False).context == expected


def test_claude_window_follows_the_latest_call_model():
    h = ClaudeHarness(env={})
    for model in ("first-model", "latest-model"):
        send(h, {"type": "assistant", "message": {"id": model, "model": model, "usage": {"input_tokens": 100}}})
    send(h, {"type": "result", "modelUsage": {"first-model": {"contextWindow": 200000}, "latest-model": {"contextWindow": 475000}}})
    assert h.evidence.context is not None
    assert h.evidence.context.window_tokens == 475000


def test_claude_synthetic_messages_are_not_model_calls():
    h = ClaudeHarness(env={})
    send(h, {"type": "assistant", "message": {"id": "call", "model": "reported-model", "usage": {"input_tokens": 100}}})
    send(h, {"type": "assistant", "message": {"id": "synthetic", "model": "<synthetic>", "usage": {"input_tokens": 0}}})
    assert h.evidence.context == ContextUsage(tokens=100, peak_tokens=100, compactions=0)


def test_claude_never_uses_another_models_window():
    h = ClaudeHarness(env={})
    send(h, {"type": "assistant", "message": {"id": "call", "model": "latest-model", "usage": {"input_tokens": 100}}})
    send(h, {"type": "result", "modelUsage": {"other-model": {"contextWindow": 475000}}})
    assert h.evidence.context == ContextUsage(tokens=100, peak_tokens=100, compactions=0)


@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(None, id="rest-225-0"),
        pytest.param(True, id="rest-225-1"),
        pytest.param(-1, id="rest-225-2"),
        pytest.param(1.5, id="rest-225-4"),
    ],
)
def test_bad_context_counts_stay_unknown(bad):
    h = CodexHarness(env={})
    row = codex_count(bad, 100)
    row["payload"]["info"]["model_context_window"] = bad
    send(h, row)
    assert h.evidence.context == ContextUsage(compactions=0)
    c = ClaudeHarness(env={})
    send(c, {"type": "assistant", "message": {"id": "a", "content": [], "usage": {"input_tokens": bad}}})
    assert c.evidence.context == ContextUsage(compactions=0)


@pytest.mark.parametrize("marker", ["compacted", "context_compacted"])
def test_codex_single_marker_formats_and_repeated_calls(marker):
    h = CodexHarness(env={})
    for _ in range(2):
        send(h, {"type": marker})
    assert h.evidence.context == ContextUsage(compactions=2)
    row = codex_count(100, 100)
    send(h, row)
    assert send(h, row) == []
    assert h.evidence.context == ContextUsage(tokens=100, peak_tokens=100, window_tokens=475000, compactions=2)
