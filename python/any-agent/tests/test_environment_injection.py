import json
import os
import stat
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from child_env import NotFound

import any_agent.harnesses.claude as c
import any_agent.harnesses.codex as x
import any_agent.harnesses.opencode as o
from any_agent import CodexAccess, LaunchInputs, PolicyHook, procs
from any_agent.harnesses.claude import ClaudeHarness
from any_agent.harnesses.codex import CodexHarness
from any_agent.harnesses.opencode import OpenCodeHarness
from any_agent.supervisor import LogWatcher


def _program(folder: Path, name: str) -> Path:
    exe = folder / name
    exe.write_text("#!/bin/sh\necho '{\"loggedIn\": true}'\n")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


def test_a_login_probe_looks_for_the_program_on_the_injected_path_only(tmp_path, monkeypatch):
    _program(tmp_path, "claude")
    _program(tmp_path, "codex")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert ClaudeHarness(env={"PATH": "/nonexistent"}).login_probe(5)[0] is None
    assert CodexHarness(env={"PATH": "/nonexistent"}).login_probe(5)[0] is None
    assert ClaudeHarness(env={"PATH": str(tmp_path)}).login_probe(5)[0] is True


def test_the_codex_rollout_folder_is_the_injected_codex_home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "ambient"))
    home = tmp_path / "injected"
    day = home / "sessions" / "2026" / "10" / "21"
    day.mkdir(parents=True)
    (day / "rollout-th-7.jsonl").write_text("{}\n")
    found = CodexHarness(env={"CODEX_HOME": str(home)}).transcript("th-7")
    assert found is not None
    assert found.endswith("rollout-th-7.jsonl")
    assert CodexHarness(env={}).transcript("th-7") is None


QUOTA_LINE = {
    "timestamp": "2026-10-21T12:00:01Z",
    "type": "event_msg",
    "payload": {"type": "token_count", "rate_limits": {"primary": {"used_percent": 40, "window_minutes": 10080, "resets_at": 1797557833}}},
}

SLOT_LAUNCHES: dict[str, Callable[[LaunchInputs], LaunchInputs]] = {
    "plain": lambda i: i,
    "resumed": lambda i: replace(i, resume="th-7"),
    "hooked": lambda i: replace(i, access_policy=CodexAccess(policy_hook=PolicyHook(command=("/python", "/hook.py")))),
    "sealed": lambda i: replace(i, sealed=True),
}


@pytest.mark.parametrize("kind", list(SLOT_LAUNCHES))
def test_a_codex_home_of_the_callers_own_is_where_the_launch_and_every_reader_look(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    slot, elsewhere = tmp_path / "slots" / "a", tmp_path / "elsewhere"
    (elsewhere / "sessions").mkdir(parents=True)
    (elsewhere / "auth.json").write_text("{}")
    env = {"HOME": str(tmp_path / "home"), "CODEX_HOME": str(elsewhere)}
    harness = CodexHarness(env=env, home=slot)
    inputs = SLOT_LAUNCHES[kind](LaunchInputs(exe="codex", cwd=str(tmp_path), model="", effort="", prompt="p", env=dict(env)))
    try:
        launched = Path(harness.launch_spec(inputs).env["CODEX_HOME"])
        assert slot.is_dir()
        assert sorted(slot.iterdir()) == ([slot / "archived_sessions", slot / "sessions"] if kind == "hooked" else [])
        if kind in {"hooked", "sealed"}:
            assert launched.parent == tmp_path / "home" / ".cache" / "any-agent" / "codex-homes"
            assert (launched / "auth.json").readlink() == slot / "auth.json"
        else:
            assert launched == slot
        day = slot / "sessions" / "2026" / "10" / "21"
        day.mkdir(parents=True, exist_ok=True)
        (day / "rollout-th-7.jsonl").write_text(json.dumps(QUOTA_LINE) + "\n")
        (slot / "models_cache.json").write_text(json.dumps({"models": [{"slug": "m", "supported_reasoning_levels": [{"effort": "low"}]}]}))
        assert harness.transcript("th-7") == str(day / "rollout-th-7.jsonl")
        assert harness.effort_levels("m") == ("low",)
        readings = harness.quota({"CODEX_HOME": str(elsewhere)}, 3)
        assert [window.used_percent for reading in readings for window in reading.windows] == [40.0]
    finally:
        harness.cleanup()


def test_a_codex_home_must_be_an_absolute_folder() -> None:
    with pytest.raises(ValueError, match="Codex home must be absolute"):
        CodexHarness(env={}, home=Path("slots/a"))


def test_opencode_data_folders_follow_the_injected_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "ambient"))
    data = tmp_path / "data"
    assert OpenCodeHarness(env={"XDG_DATA_HOME": str(data)}).log_dir == data / "opencode" / "log"
    assert OpenCodeHarness(env={"XDG_DATA_HOME": "rel"}).log_dir == Path.home() / ".local" / "share" / "opencode" / "log"


def test_opencode_is_found_on_the_path_then_in_its_own_bin_and_a_miss_raises(tmp_path):
    with pytest.raises(NotFound):
        OpenCodeHarness(env={"PATH": ""}).find_exe()
    own = Path.home() / ".opencode" / "bin"
    own.mkdir(parents=True)
    _program(own, "opencode")
    assert OpenCodeHarness(env={"PATH": ""}).find_exe() == str(own / "opencode")
    elsewhere = tmp_path / "bin"
    elsewhere.mkdir()
    _program(elsewhere, "opencode")
    assert OpenCodeHarness(env={"PATH": str(elsewhere)}).find_exe() == str(elsewhere / "opencode")
    (own / "opencode").unlink()
    with pytest.raises(NotFound):
        OpenCodeHarness(env={"PATH": ""}).find_exe()


def test_the_harnesses_read_no_process_environment():
    for mod in (c, x, o):
        source = Path(mod.__file__).read_text(encoding="utf-8")
        assert "os.environ" not in source, mod.__name__
        assert "shutil.which" not in source, mod.__name__


def test_the_log_watcher_reports_the_first_limit_in_file_name_order(tmp_path, monkeypatch):
    for name in ("b.log", "a.log"):
        (tmp_path / name).write_text("")
    watcher = LogWatcher(tmp_path, lambda line: "limit" in line, lambda line: False)
    (tmp_path / "b.log").write_text("limit from b\n")
    (tmp_path / "a.log").write_text("limit from a\n")
    real = Path.glob
    monkeypatch.setattr(Path, "glob", lambda self, pattern: iter(sorted(real(self, pattern), reverse=True)))
    stop = watcher.poll()
    assert stop is not None
    assert stop.msg == "limit from a"


def test_no_stop_grace_variable_is_read():
    assert "environ" not in Path(procs.__file__).read_text(encoding="utf-8")
    assert os.environ.get("ANY_AGENT_STOP_GRACE") is None or procs.GRACE_S == 5
