"""The index of the user's sessions and ``status --all`` (scenario 15), ``open`` and ``logs``: real supervisors, real services."""

from __future__ import annotations

import json
import os
import signal
import stat
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from process_lock import probe
from stream_proc import alive

from any_dev.__main__ import main

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable

    from tests.conftest import Dev  # pyrefly: ignore[missing-import]


def _pair(dev: Callable[[str], Dev], *names: str) -> list[Dev]:
    """Worktrees that each run an api and a primary web, both up."""
    made = []
    for name in names:
        wt = dev(name)
        wt.write(wt.service("api") + wt.service("web", options='needs = ["api"]\nprimary = true'))
        assert wt.cli("up").returncode == 0
        made.append(wt)
    return made


def _rows(anywhere: Callable[..., subprocess.CompletedProcess[str]], cwd: Path) -> list[dict[str, object]]:
    result = anywhere("status", "--all", "--json", cwd=cwd)
    assert result.returncode == 0, result.stderr
    rows: list[dict[str, object]] = json.loads(result.stdout)
    return rows


def _pointers(state: Path) -> list[Path]:
    return sorted((state / "any-dev" / "sessions").glob("*.json"))


def test_status_all_from_another_folder_lists_every_service_of_both_worktrees(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path, _state_home: Path
) -> None:
    one, two = _pair(dev, "alpha", "beta")
    away = tmp_path / "elsewhere"
    away.mkdir()
    rows = _rows(anywhere, away)
    assert sorted((r["session"], r["service"]) for r in rows) == [
        ("alpha@alpha", "api"),
        ("alpha@alpha", "web"),
        ("beta@beta", "api"),
        ("beta@beta", "web"),
    ]
    by_key = {(r["worktree"], r["service"]): r for r in rows}
    for wt in (one, two):
        for name, url in wt.urls().items():
            row = by_key[(str(wt.root), name)]
            assert (row["url"], row["state"], row["pid"]) == (url, "up", wt.pids()[name])
            assert str(row["url"]).startswith("http://127.0.0.1:")
    assert set(rows[0]) == {"session", "repo", "worktree", "service", "state", "url", "pid", "age_s", "primary", "listens"}
    assert len(_pointers(_state_home)) == 2


def test_the_table_is_small_and_has_no_prose(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    _pair(dev, "alpha")
    result = anywhere("status", "--all", cwd=tmp_path)
    lines = result.stdout.splitlines()
    assert result.returncode == 0
    assert lines[0].split() == ["SESSION", "SERVICE", "STATE", "URL", "PID", "AGE", "WORKTREE"]
    assert len(lines) == 3
    assert "http://127.0.0.1:" in lines[1]


def test_a_dead_sessions_pointer_is_deleted_and_its_entry_is_absent(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path, _state_home: Path
) -> None:
    alive_wt, dead_wt = _pair(dev, "alive", "dead")
    pid, start = dead_wt.supervisor()
    assert len(_pointers(_state_home)) == 2
    os.kill(pid, signal.SIGKILL)
    dead_wt.wait_until(lambda: not alive(pid, start) and not probe(dead_wt.root / ".cache" / "dev" / "session.lock").held, 30)
    rows = _rows(anywhere, tmp_path)
    assert {r["worktree"] for r in rows} == {str(alive_wt.root)}
    assert len(_pointers(_state_home)) == 1
    assert str(alive_wt.root) in _pointers(_state_home)[0].read_text(encoding="utf-8")


def test_a_pointer_whose_pid_now_belongs_to_another_process_is_dead(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], tmp_path: Path, _state_home: Path
) -> None:
    sessions = _state_home / "any-dev" / "sessions"
    sessions.mkdir(parents=True)
    recycled = sessions / "recycled.json"
    recycled.write_text(json.dumps({"worktree": str(tmp_path), "pid": os.getpid(), "start": "not-its-start"}), encoding="utf-8")
    gone = sessions / "gone.json"
    gone.write_text(json.dumps({"worktree": str(tmp_path / "removed"), "pid": os.getpid(), "start": ""}), encoding="utf-8")
    broken = sessions / "broken.json"
    broken.write_text("{", encoding="utf-8")
    assert _rows(anywhere, tmp_path) == []
    assert _pointers(_state_home) == []


def test_an_unwritable_index_is_said_once_and_the_session_still_works(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the state folder should be", encoding="utf-8")
    wt = dev("wt")
    wt.write(wt.service("api"))
    up = anywhere("up", "--root", str(wt.root), "--max-idle", "600", cwd=tmp_path, env={"XDG_STATE_HOME": str(blocker)})
    assert up.returncode == 0, up.stderr
    assert up.stderr.count("index unavailable") == 1
    assert wt.status().ok
    listed = anywhere("status", "--all", cwd=tmp_path, env={"XDG_STATE_HOME": str(blocker)})
    assert listed.returncode == 0
    assert listed.stderr.count("index unavailable") == 1


def test_a_read_only_index_keeps_what_it_cannot_delete_visible_as_a_problem(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path, _state_home: Path
) -> None:
    (wt,) = _pair(dev, "wt")
    sessions = _state_home / "any-dev" / "sessions"
    stale = sessions / "stale.json"
    stale.write_text(json.dumps({"worktree": str(tmp_path), "pid": os.getpid(), "start": "other"}), encoding="utf-8")
    sessions.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        result = anywhere("status", "--all", "--json", cwd=tmp_path)
    finally:
        sessions.chmod(stat.S_IRWXU)
    assert result.returncode == 0
    assert result.stderr.count("index unavailable") == 1
    assert {r["worktree"] for r in json.loads(result.stdout)} == {str(wt.root)}


def test_open_from_outside_with_two_sessions_refuses_and_names_both(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    _pair(dev, "alpha", "beta")
    result = anywhere("open", cwd=tmp_path)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "alpha@alpha" in result.stderr
    assert "beta@beta" in result.stderr


def test_open_prints_the_primary_url_and_a_prefix_picks_one_session(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    one, _two = _pair(dev, "alpha", "beta")
    picked = anywhere("open", "--session", "alpha", cwd=tmp_path)
    assert picked.stdout.strip() == one.urls()["web"]
    named = anywhere("open", "api", "--root", str(one.root), cwd=tmp_path)
    assert named.stdout.strip() == one.urls()["api"]
    inside = anywhere("open", cwd=one.root)
    assert inside.stdout.strip() == one.urls()["web"]


def test_open_hands_the_url_to_the_browser_only_when_asked_without_a_terminal(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    (wt,) = _pair(dev, "alpha")
    opener = tmp_path / "opener.py"
    seen = tmp_path / "opened.txt"
    opener.write_text(f"import sys\nopen({str(seen)!r}, 'w').write(sys.argv[1])\n", encoding="utf-8")
    browser = {"BROWSER": f"{sys.executable} {opener} %s"}
    quiet = anywhere("open", cwd=wt.root, env=browser)
    assert (quiet.returncode, seen.exists()) == (0, False)
    asked = anywhere("open", "--open", cwd=wt.root, env=browser)
    assert asked.returncode == 0
    assert seen.read_text(encoding="utf-8") == wt.urls()["web"]


def test_logs_prints_the_last_lines_of_one_services_log(
    anywhere: Callable[..., subprocess.CompletedProcess[str]], dev: Callable[[str], Dev], tmp_path: Path
) -> None:
    (wt,) = _pair(dev, "alpha")
    log = wt.root / ".cache" / "dev" / "logs" / "api.log"
    with log.open("a", encoding="utf-8") as handle:
        handle.writelines(f"line {n}\n" for n in range(10))
    result = anywhere("logs", "api", "--tail", "3", cwd=wt.root)
    assert result.stdout.splitlines() == ["line 7", "line 8", "line 9"]
    outside = anywhere("logs", "api", "--tail", "1", "--session", "alpha", cwd=tmp_path)
    assert outside.stdout.splitlines() == ["line 9"]
    assert anywhere("logs", "nope", cwd=wt.root).returncode == 1


def test_the_console_script_is_the_same_entry_point() -> None:
    manifest = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8"))
    assert manifest["project"]["scripts"] == {"any-dev": "any_dev.__main__:main"}
    assert callable(main)


def test_restart_on_restarts_that_service_alone_and_its_url_stays(dev: Callable[[str], Dev]) -> None:
    wt = dev("wt")
    (wt.root / "api-src").mkdir(parents=True)
    (wt.root / "web-src").mkdir()
    wt.write(
        wt.service("api", options='restart_on = ["api-src/**/*.txt"]')
        + wt.service("web", options='needs = ["api"]\nprimary = true\nrestart_on = ["web-src/*.txt"]')
    )
    assert wt.cli("up").returncode == 0
    urls, pids, supervisor = wt.urls(), wt.pids(), wt.supervisor()
    (wt.root / "api-src" / "app.txt").write_text("edited", encoding="utf-8")
    wt.wait_until(lambda: wt.pids()["api"] not in {0, pids["api"]} and wt.status().ok, 60)
    assert wt.urls() == urls
    assert wt.pids()["web"] == pids["web"]
    assert wt.supervisor() == supervisor
    assert wt.fetch(urls["api"], "/pid") == str(wt.pids()["api"])
