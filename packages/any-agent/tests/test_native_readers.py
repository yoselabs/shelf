"""Harness-owned native metadata, with all homes injected and no live CLI."""

import json
from pathlib import Path

import pytest

import any_agent as agent


@pytest.mark.parametrize("cls", [agent.ClaudeHarness, agent.CodexHarness, agent.OpenCodeHarness, agent.PiHarness])
def test_native_readers_are_available_on_every_harness(tmp_path, cls):
    harness = cls(env={"HOME": str(tmp_path)})
    assert harness.quota({"HOME": str(tmp_path)}, 3) == ()
    if cls is agent.CodexHarness:
        path = tmp_path / "rollout.jsonl"
        path.write_bytes((Path(__file__).parent / "golden" / "rollout_telemetry.jsonl").read_bytes())
        assert harness.turns(path) == agent.rollout_turns(path)
    else:
        assert harness.turns(tmp_path / "absent") == ()


def test_codex_quota_uses_custom_home_newest_evidence_and_bounded_days(tmp_path):
    env = {"HOME": str(tmp_path / "unused"), "CODEX_HOME": str(tmp_path / "custom")}
    for day, at, used in [("01", "12:00:30", 99), ("02", "12:00:20", 40), ("03", "12:00:10", 50)]:
        folder = Path(env["CODEX_HOME"]) / "sessions" / "2026" / "12" / day
        folder.mkdir(parents=True)
        row = {
            "timestamp": f"2026-12-11T{at}Z",
            "payload": {
                "rate_limits": {
                    "primary": {"used_percent": used, "window_minutes": 300, "resets_at": 123},
                }
            },
        }
        (folder / "rollout-a.jsonl").write_text(json.dumps(row) + "\n")
    (reading,) = agent.CodexHarness(env=env).quota(env, 2)
    assert reading.source == "codex"
    assert reading.windows[0].label == "5 h"
    assert reading.windows[0].used_percent == 40
    assert reading.windows[0].resets_at == 123
    with pytest.raises(ValueError, match="days"):
        agent.CodexHarness(env=env).quota(env, 0)


@pytest.mark.parametrize(
    "kind,variable,home_variable",
    [
        ("claude", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"),
        ("codex", "CODEX_THREAD_ID", "CODEX_HOME"),
    ],
)
def test_host_metadata_honors_custom_home_and_latest_title(tmp_path, kind, variable, home_variable):
    ident = "12345678-abcd-abcd-abcd-123456789abc"
    env = {"HOME": str(tmp_path / "unused"), variable: ident, home_variable: str(tmp_path / "custom")}
    path = tmp_path / "custom" / ("session_index.jsonl" if kind == "codex" else f"projects/work/{ident}.jsonl")
    path.parent.mkdir(parents=True)
    row = (
        {"id": ident, "thread_name": "Newest"}
        if kind == "codex"
        else {
            "type": "custom-title",
            "sessionId": ident,
            "customTitle": "Newest",
        }
    )
    path.write_text("garbage\n" + json.dumps(row) + "\n")
    host = agent.host_conversation(env)
    assert host is not None
    assert (host.kind, host.parent_id, host.title) == (kind, ident, "Newest")
    assert agent.host_conversation(env, kind, ident) == host


def test_host_precedence_absence_and_non_uuid_ids(tmp_path):
    assert agent.host_conversation({"HOME": str(tmp_path)}) is None
    env = {"HOME": str(tmp_path), "CLAUDE_CODE_SESSION_ID": "opaque", "CODEX_THREAD_ID": "other"}
    host = agent.host_conversation(env)
    assert host is not None
    assert (host.kind, host.parent_id, host.title) == ("claude", "opaque", None)


def test_host_titles_ignore_torn_tail_and_outside_symlinks(tmp_path):
    ident = "12345678-abcd-abcd-abcd-123456789abc"
    env = {"HOME": str(tmp_path), "CLAUDE_CODE_SESSION_ID": ident}
    root = tmp_path / ".claude" / "projects" / "work"
    root.mkdir(parents=True)
    outside = tmp_path / "outside.jsonl"
    row = {"type": "custom-title", "sessionId": ident, "customTitle": "outside"}
    outside.write_text(json.dumps(row) + "\n")
    path = root / f"{ident}.jsonl"
    path.symlink_to(outside)
    host = agent.host_conversation(env)
    assert host is not None and host.title is None
    path.unlink()
    path.write_text(json.dumps(row | {"customTitle": "complete"}) + "\n" + json.dumps(row))
    host = agent.host_conversation(env)
    assert host is not None and host.title == "complete"


def test_supported_readers_report_io_failure_to_the_caller(tmp_path):
    hx = agent.CodexHarness(env={"HOME": str(tmp_path)})
    with pytest.raises(FileNotFoundError):
        hx.turns(tmp_path / "missing")


@pytest.mark.parametrize("kind,parent_id", [("codex", ""), ("", "id"), ("pi", "id")])
def test_explicit_host_query_requires_supported_complete_pair(kind, parent_id):
    with pytest.raises(ValueError):
        agent.host_conversation({}, kind, parent_id)
