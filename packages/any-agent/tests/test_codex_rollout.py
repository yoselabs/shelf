import json
import os
import sys
import types
import zlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from any_agent import ContextUsage, quota_windows, rollout_turns
from any_agent import events as ev
from any_agent.harnesses import codex_quota, codex_rollout
from any_agent.harnesses.codex import CodexHarness

REF = "01a1891e-1155-77b1-af0a-f0d2b004bf08"


def count(at: str, total: int | None, *, ordinal: int = 0) -> dict:
    info = None
    if total is not None:
        usage = {"input_tokens": total, "cached_input_tokens": total // 2, "output_tokens": total // 10, "reasoning_output_tokens": 0}
        info = {"total_token_usage": usage, "last_token_usage": usage}
    return {"timestamp": at, "ordinal": ordinal, "type": "event_msg", "payload": {"type": "token_count", "info": info}}


def rollout(tmp_path: Path, rows: list[dict]) -> Path:
    folder = tmp_path / "sessions" / "2026" / "11" / "14"
    folder.mkdir(parents=True)
    (folder / f"rollout-2026-11-14T10-00-00-{REF}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return tmp_path / "sessions"


def test_three_requests_are_three_and_a_repeated_total_or_an_empty_info_is_not_a_request(tmp_path):
    rows = [
        count("2026-11-14T10:00:01.000Z", 100),
        count("2026-11-14T10:00:02.000Z", 100),
        count("2026-11-14T10:00:03.000Z", None),
        {"timestamp": "2026-11-14T10:00:04.000Z", "type": "response_item", "payload": {"type": "function_call"}},
        count("2026-11-14T10:00:05.000Z", 250),
        count("2026-11-14T10:00:06.000Z", 400),
    ]
    used = codex_rollout.read(rollout(tmp_path, rows), REF)
    assert used is not None
    assert used.requests == 3
    assert used.tokens() == {"in": 400, "cached": 200, "out": 40, "reasoning": 0}


def test_a_resumed_thread_counts_only_the_requests_since_the_run_began(tmp_path):
    rows = [count("2026-11-14T10:00:01.000Z", 100), count("2026-11-14T10:00:02.000Z", 200), count("2026-11-14T11:00:01.000Z", 300)]
    since = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp()
    used = codex_rollout.read(rollout(tmp_path, rows), REF, since)
    assert used is not None
    assert (used.requests, used.before["input_tokens"], used.total["input_tokens"]) == (1, 200, 300)


def test_no_rollout_is_none_not_an_error(tmp_path):
    assert codex_rollout.read(tmp_path, REF) is None


def test_a_killed_codex_run_reports_the_rollouts_requests_and_tokens_and_says_the_usage_is_incomplete(tmp_path):
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, [count("2026-11-14T10:00:01.000Z", 100), count("2026-11-14T10:00:02.000Z", 300)])
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    res = h.summary(-15, "", "", None, True).res
    assert (res["requests"], res["tokens"], res["usage_incomplete"], res["turns"]) == (
        2,
        {"in": 300, "cached": 150, "out": 30, "reasoning": 0},
        True,
        None,
    )


def test_a_finished_codex_run_keeps_the_stream_tokens_and_is_complete(tmp_path):
    h = CodexHarness(env={})
    h.sessions = rollout(
        tmp_path, [count("2026-11-14T10:00:01.000Z", 100), count("2026-11-14T10:00:02.000Z", 300), count("2026-11-14T10:00:03.000Z", 500)]
    )
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    h.parse_line(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 500, "cached_input_tokens": 250, "output_tokens": 9}}))
    res = h.summary(0, "", "", None, False).res
    assert (res["requests"], res["tokens"], res["usage_incomplete"]) == (3, {"in": 500, "cached": 250, "out": 9}, False)


def test_reasoning_tokens_come_from_the_stream_turn_and_the_rollout_and_are_absent_when_unreported(tmp_path):
    h = CodexHarness(env={})
    h.parse_line(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {"input_tokens": 9, "cached_input_tokens": 1, "output_tokens": 5, "reasoning_output_tokens": 3},
            }
        )
    )
    assert h.evidence.tokens == {"in": 9, "cached": 1, "out": 5, "reasoning": 3}
    quiet = CodexHarness(env={})
    quiet.parse_line(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 9, "output_tokens": 5}}))
    assert quiet.evidence.tokens == {"in": 9, "cached": None, "out": 5}
    usage = {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 8, "reasoning_output_tokens": 6}
    rows = [
        {
            "timestamp": "2026-11-14T10:00:01.000Z",
            "type": "event_msg",
            "payload": {"type": "token_count", "info": {"total_token_usage": usage, "last_token_usage": usage}},
        }
    ]
    used = codex_rollout.read(rollout(tmp_path, rows), REF)
    assert used is not None
    assert used.tokens() == {"in": 10, "cached": 0, "out": 8, "reasoning": 6}


@pytest.mark.parametrize("prior", [0, 100, 300])
@pytest.mark.parametrize("finished", [False, True])
def test_summary_usage_is_invocation_delta_with_thread_total(tmp_path, prior, finished):
    rows = [] if not prior else [count("2026-11-14T10:00:01Z", prior)]
    rows += [count("2026-11-14T11:00:01Z", prior + 200)]
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, rows)
    h.began = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp() if prior else 0.0
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    if finished:
        h.parse_line(
            json.dumps(
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": prior + 200,
                        "cached_input_tokens": (prior + 200) // 2,
                        "output_tokens": (prior + 200) // 10,
                        "reasoning_output_tokens": 0,
                    },
                }
            )
        )
    usage = h.summary(0 if finished else -15, "", "", None, not finished).usage()
    assert usage is not None
    assert usage.cumulative is not None
    assert (usage.input, usage.cached, usage.output, usage.reasoning, usage.requests) == (200, 100, 20, 0, 1)
    assert usage.cumulative.input == prior + 200
    assert usage.incomplete is not finished


@pytest.mark.parametrize("with_rollout", [False, True])
@pytest.mark.parametrize("resumed", [False, True])
def test_missing_token_events_never_invent_resume_baseline(tmp_path, with_rollout, resumed):
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, [{"type": "turn_context", "payload": {}}]) if with_rollout else tmp_path
    h.began = 1.0 if resumed else 0.0
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    h.parse_line(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 500, "output_tokens": 20}}))
    usage = h.summary(0, "", "", None, False).usage()
    assert usage is not None
    assert usage.cumulative is not None
    assert usage.input == (None if resumed else 500)
    assert usage.cached is None
    assert usage.cumulative.input == 500
    assert usage.requests == 1


@pytest.mark.parametrize("resumed", [False, True])
def test_partial_rollout_fields_stay_unknown(tmp_path, resumed):
    before = count("2026-11-14T10:00:01Z", 100)
    after = count("2026-11-14T11:00:01Z", 300)
    del before["payload"]["info"]["total_token_usage"]["cached_input_tokens"]
    del after["payload"]["info"]["total_token_usage"]["reasoning_output_tokens"]
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, [before, after] if resumed else [after])
    h.began = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp() if resumed else 0.0
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    usage = h.summary(-15, "", "", None, True).usage()
    assert usage is not None
    assert usage.cumulative is not None
    assert usage.input == (200 if resumed else 300)
    assert usage.cached == (None if resumed else 150)
    assert usage.reasoning is None
    assert usage.incomplete is True


def test_resume_without_prior_token_events_cannot_infer_delta(tmp_path):
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, [count("2026-11-14T11:00:01Z", 300)])
    h.began = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp()
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    usage = h.summary(-15, "", "", None, True).usage()
    assert usage is not None
    assert usage.cumulative is not None
    assert usage.input is None
    assert usage.output is None
    assert usage.requests == 1
    assert usage.cumulative.input == 300
    assert usage.incomplete is True


def test_context_recovery_is_invocation_scoped_and_compaction_pairs_count_once(tmp_path):
    old = count("2026-11-14T10:00:01Z", 900000)
    first = count("2026-11-14T11:00:01Z", 1149000)
    first["payload"]["info"]["last_token_usage"]["input_tokens"] = 249000
    first["payload"]["info"]["model_context_window"] = 475000
    last = count("2026-11-14T11:00:05Z", 1191000)
    last["payload"]["info"]["last_token_usage"]["input_tokens"] = 42000
    rows = [
        old,
        {"timestamp": "2026-11-14T10:00:02Z", "type": "compacted", "payload": {}},
        first,
        {"timestamp": "2026-11-14T11:00:02Z", "type": "event_msg", "payload": {"type": "context_compacted"}},
        {"timestamp": "2026-11-14T11:00:03Z", "type": "compacted", "payload": {"message": ""}},
        last,
    ]
    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, rows)
    h.began = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp()
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    path = codex_rollout.find(h.sessions, REF)
    assert path is not None
    with path.open("a") as output:
        output.write('{"type":')
    assert h.summary(-15, "", "", None, True).context == ContextUsage(
        tokens=42000,
        peak_tokens=249000,
        window_tokens=475000,
        compactions=1,
    )


STAMP = "rollout-2026-11-14T10-00-00"
REVERT = "0199a213-81c0-7800-8aa1-bbab2a035a53"
LIMITED: dict[str, object] = {
    "timestamp": "2026-11-14T10:00:02.000Z",
    "type": "event_msg",
    "payload": {
        "type": "token_count",
        "info": None,
        "rate_limits": {
            "primary": {"used_percent": 100, "window_minutes": 300, "resets_at": 1800000000},
            "rate_limit_reached_type": "rate_limit_reached",
        },
    },
}


def place(tmp_path: Path, where: str, mtime: int = 100, rows: tuple[dict[str, object], ...] = ()) -> Path:
    path = tmp_path / where
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: tuple[dict[str, object], ...] = rows or (count("2026-11-14T10:00:01.000Z", 100), LIMITED)
    body = "".join(json.dumps(r) + "\n" for r in lines).encode()
    path.write_bytes(zlib.compress(body) if path.suffix == ".zst" else body)
    os.utime(path, (mtime, mtime))
    return path


def zstd(monkeypatch: pytest.MonkeyPatch, *, available: bool) -> None:
    fake = types.SimpleNamespace(decompress=zlib.decompress, ZstdError=zlib.error) if available else None
    monkeypatch.setitem(sys.modules, "compression.zstd", fake)


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ([f"sessions/2026/11/14/{STAMP}-{REF}.jsonl"], 0),
        ([f"sessions/2026/11/14/{STAMP}-{REF}_{REVERT}.jsonl"], 0),
        ([f"sessions/2026/11/14/{STAMP}-{REF}.jsonl.zst"], 0),
        ([f"sessions/2026/11/14/{STAMP}-{REF}_{REVERT}.jsonl.zst"], 0),
        ([f"archived_sessions/{STAMP}-{REF}.jsonl"], 0),
        ([f"archived_sessions/2026/11/14/{STAMP}-{REF}.jsonl.zst"], 0),
        ([f"sessions/2026/11/14/{STAMP}-{REF}.jsonl", f"sessions/2026/11/15/{STAMP}-{REF}_{REVERT}.jsonl"], 1),
        ([f"sessions/2026/11/14/{STAMP}-{REF}_{REVERT}.jsonl", f"sessions/2026/11/14/{STAMP}-{REF}.jsonl"], 1),
        ([f"sessions/2026/11/14/{STAMP}-{REF}.jsonl", f"sessions/2026/11/15/{STAMP}-{REF}.jsonl.zst"], 0),
        ([f"sessions/2026/11/14/{STAMP}-{REVERT}.jsonl", f"sessions/2026/11/14/{STAMP}-{REVERT}_{REF}.jsonl"], None),
    ],
)
def test_the_rollout_of_a_thread_is_found_reverted_compressed_or_archived(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: list[str], expected: int | None
) -> None:
    zstd(monkeypatch, available=True)
    placed = [place(tmp_path, where, mtime=100 + n) for n, where in enumerate(files)]
    wanted = placed[expected] if expected is not None else None
    assert codex_rollout.find(tmp_path / "sessions", REF) == wanted
    h = CodexHarness(env={})
    h.sessions = tmp_path / "sessions"
    assert h.transcript(REF) == (str(wanted) if wanted else None)
    used = codex_rollout.read(tmp_path / "sessions", REF)
    assert (used.requests if used else None) == (1 if wanted else None)


@pytest.mark.parametrize("codec", ["zstd", "none"])
def test_a_compressed_rollout_is_read_where_zstd_exists_and_is_found_but_unreadable_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codec: str
) -> None:
    available = codec == "zstd"
    zstd(monkeypatch, available=available)
    path = place(tmp_path, f"sessions/2026/11/14/{STAMP}-{REF}.jsonl.zst")
    h = CodexHarness(env={})
    h.sessions = tmp_path / "sessions"
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    summary = h.summary(1, "", "", None, timed_out=False)
    assert h.transcript(REF) == str(path)
    assert (summary.res["requests"], [limit.window for limit in summary.rate_limits]) == ((1, ["primary"]) if available else (None, []))
    assert len(codex_quota.read(tmp_path / "sessions", 3)) == (1 if available else 0)
    if available:
        assert len(rollout_turns(path)) == 1
        assert len(quota_windows(path)) == 1
    else:
        for reader in (rollout_turns, quota_windows):
            with pytest.raises(OSError, match=r"compression\.zstd"):
                reader(path)


def test_a_corrupt_compressed_rollout_is_unreadable_not_a_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    zstd(monkeypatch, available=True)
    path = place(tmp_path, f"sessions/2026/11/14/{STAMP}-{REF}.jsonl.zst")
    path.write_bytes(b"not compressed")
    assert codex_rollout.read(tmp_path / "sessions", REF) is None
    assert codex_rollout.meta(tmp_path / "sessions", REF) == codex_rollout.Meta()
    with pytest.raises(OSError, match="rollout"):
        quota_windows(path)


def test_real_zstd_round_trips_where_the_interpreter_has_it(tmp_path: Path) -> None:
    real = pytest.importorskip("compression.zstd")
    path = place(tmp_path, f"sessions/2026/11/14/{STAMP}-{REF}.jsonl")
    packed = path.with_name(path.name + ".zst")
    packed.write_bytes(real.compress(path.read_bytes()))
    assert quota_windows(packed) == quota_windows(path)


@pytest.mark.parametrize(
    ("usage", "written"),
    [
        ({"input_tokens": 9, "cached_input_tokens": 1, "cache_write_input_tokens": 4, "output_tokens": 5}, 4),
        ({"input_tokens": 9, "cached_input_tokens": 1, "cache_write_input_tokens": 0, "output_tokens": 5}, 0),
        ({"input_tokens": 9, "cached_input_tokens": 1, "output_tokens": 5}, None),
    ],
)
def test_cache_write_tokens_come_from_the_stream_turn_and_the_rollout_and_are_absent_when_unreported(
    tmp_path: Path, usage: dict[str, int], written: int | None
) -> None:
    extra = {} if written is None else {"cache_write": written}
    h = CodexHarness(env={})
    (done,) = h.parse_line(json.dumps({"type": "turn.completed", "usage": usage}))
    assert isinstance(done, ev.TurnDone)
    assert done.usage is not None
    assert (done.usage.cache_write, h.evidence.tokens) == (usage.get("cache_write_input_tokens"), {"in": 9, "cached": 1, "out": 5} | extra)
    row: dict[str, object] = {
        "timestamp": "2026-11-14T10:00:01.000Z",
        "type": "event_msg",
        "payload": {"type": "token_count", "info": {"total_token_usage": usage, "last_token_usage": usage}},
    }
    used = codex_rollout.read(rollout(tmp_path, [row]), REF)
    assert used is not None
    assert used.tokens() == {"in": 9, "cached": 1, "out": 5} | extra
    (request,) = CodexHarness(env={}).parse_line(json.dumps(row))
    assert isinstance(request, ev.Tokens)
    assert request.cache_write == usage.get("cache_write_input_tokens")


@pytest.mark.parametrize(("before", "after", "delta"), [(4, 10, 6), (None, 10, None), (None, None, "absent")])
def test_a_resumed_run_reports_the_cache_writes_of_this_invocation_only(
    tmp_path: Path, before: int | None, after: int | None, delta: int | str | None
) -> None:
    def row(at: str, total: int, written: int | None) -> dict[str, object]:
        usage = {"input_tokens": total, "cached_input_tokens": 0, "output_tokens": 1, "reasoning_output_tokens": 0}
        usage |= {} if written is None else {"cache_write_input_tokens": written}
        return {
            "timestamp": at,
            "type": "event_msg",
            "payload": {"type": "token_count", "info": {"total_token_usage": usage, "last_token_usage": usage}},
        }

    h = CodexHarness(env={})
    h.sessions = rollout(tmp_path, [row("2026-11-14T10:00:01Z", 100, before), row("2026-11-14T11:00:01Z", 300, after)])
    h.began = datetime(2026, 11, 14, 10, 30, tzinfo=UTC).timestamp()
    h.parse_line(json.dumps({"type": "thread.started", "thread_id": REF}))
    tokens = h.summary(-15, "", "", None, timed_out=True).res["tokens"]
    assert isinstance(tokens, dict)
    assert (tokens["in"], tokens.get("cache_write", "absent")) == (200, delta)
