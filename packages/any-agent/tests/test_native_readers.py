"""Harness-owned native metadata, with all homes injected and no live CLI."""

import json
import os
from datetime import UTC, datetime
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


def _quota_rollout(home, day, name, mtime, reports):
    path = home / "sessions" / "2026" / "12" / day / f"rollout-{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(
            json.dumps(
                {
                    "timestamp": datetime.fromtimestamp(at, UTC).isoformat(),
                    "payload": {"rate_limits": {"primary": {"used_percent": used, "window_minutes": 300}}},
                }
            )
            + "\n"
            for at, used in reports
        )
    )
    assert all(at <= mtime for at, _ in reports)
    os.utime(path, (mtime, mtime))
    return path


@pytest.mark.parametrize(
    "files,expected",
    [
        ([("01", "a", 30, [(10, 10)]), ("02", "b", 25, [(25, 20)]), ("03", "c", 20, [(20, 30)])], 20),
        ([("01", "a", 30, [(20, 10)]), ("01", "b", 30, [(25, 20)])], 20),
        ([("01", "a", 20, [(20, 10)]), ("01", "b", 30, [(20, 20)])], 10),
        ([("01", "a", 20, [(20, 10)]), ("02", "a", 30, [(20, 20)])], 10),
        ([("01", "a", 30, [(20, 10), (20, 20), (10, 30)])], 10),
        ([("01", "a", 30, []), ("02", "b", 20, [(20, 10)])], 10),
        ([("01", "a", 30, [])], None),
    ],
)
def test_codex_quota_matches_exhaustive_scan_with_mtime_bounds_and_ties(tmp_path, files, expected):
    paths = [_quota_rollout(tmp_path, *file) for file in files]
    readings = [reading for path in sorted(paths) for reading in agent.quota_windows(path)]
    best = max(readings, key=lambda reading: reading.at, default=None)
    env = {"CODEX_HOME": str(tmp_path)}
    result = agent.CodexHarness(env=env).quota(env, 3)
    assert result == ((best,) if best is not None else ())
    assert (result[0].windows[0].used_percent if result else None) == expected


@pytest.mark.parametrize("bad", ["corrupt", "unreadable", "vanished"])
@pytest.mark.parametrize("valid", [True, False])
def test_codex_quota_skips_bad_newest_rollout(tmp_path, monkeypatch, bad, valid):
    newest = _quota_rollout(tmp_path, "03", "new", 30, [])
    if bad == "corrupt":
        newest.write_bytes(b'not json\n\xff\n{"torn":')
        os.utime(newest, (30, 30))
    original_open, original_stat = Path.open, Path.stat

    def open_rollout(path, *args, **kwargs):
        if path == newest and bad == "unreadable":
            raise PermissionError(path)
        return original_open(path, *args, **kwargs)

    def stat_rollout(path, *args, **kwargs):
        if path == newest and bad == "vanished":
            raise FileNotFoundError(path)
        return original_stat(path, *args, **kwargs)

    older = _quota_rollout(tmp_path, "02", "old", 20, [(20, 40)] if valid else [])
    expected = agent.quota_windows(older)
    monkeypatch.setattr(Path, "open", open_rollout)
    monkeypatch.setattr(Path, "stat", stat_rollout)
    env = {"CODEX_HOME": str(tmp_path)}
    assert agent.CodexHarness(env=env).quota(env, 3) == expected


@pytest.mark.parametrize("empty_newer", [0, 1, 2])
def test_codex_quota_opens_only_files_that_can_improve_the_reading(tmp_path, monkeypatch, empty_newer):
    paths = [_quota_rollout(tmp_path, f"{n % 3 + 1:02}", f"{n:03}", n, [(n, n % 100)]) for n in range(160)]
    newer = [_quota_rollout(tmp_path, "03", f"empty-{n}", 160 + n, []) for n in range(empty_newer)]
    expected = agent.quota_windows(paths[-1])
    opened = []
    original_open = Path.open

    def open_rollout(path, *args, **kwargs):
        opened.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_rollout)
    env = {"CODEX_HOME": str(tmp_path)}
    assert agent.CodexHarness(env=env).quota(env, 3) == expected
    assert opened == [*reversed(newer), paths[-1]]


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
