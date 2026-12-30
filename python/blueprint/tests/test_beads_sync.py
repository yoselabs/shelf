from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.git_hooks.hooks import hooks_in
from blueprint.init import RECIPES
from python.blueprint.tests.runtime_support import call

from blueprint import apply as row_fixes
from blueprint import task_sync

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

SYNC = "blueprint task-sync"


def _sync_fixture(repo: Repo, mode: str) -> Path:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    database = repo.root / ".beads/embeddeddolt"
    database.mkdir()
    noms = database / "tasks/.dolt/noms"
    noms.mkdir(parents=True)
    (noms / "manifest").write_text("initial manifest")
    (noms / ("v" * 32)).write_text("initial journal")
    repo.env.update(SYNC_DATABASE=str(database), SYNC_MODE=mode)
    tool = repo.bin_dir / "bd"
    tool.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, sys, time\n"
        "db = pathlib.Path(os.environ['SYNC_DATABASE'])\n"
        "if sys.argv[1:] == ['--readonly', 'where']:\n"
        "    if os.environ.get('SYNC_WHERE') == 'locked': time.sleep(60)\n"
        "    print(f'{db.parent}\\n  database: {db}')\n"
        "    sys.exit(0)\n"
        "assert sys.argv[1:] == ['sync']\n"
        "calls = db.resolve().parent / '.blueprint-sync/calls'\n"
        "count = len(calls.read_text().splitlines()) if calls.exists() else 0\n"
        "with calls.open('a') as out: out.write(f'{os.getpid()}\\n')\n"
        "mode = os.environ['SYNC_MODE']\n"
        "if mode == 'hang': time.sleep(60)\n"
        "if mode == 'recover' and count == 0: sys.exit(3)\n"
        "if mode == 'fail':\n"
        "    print('merge conflict', file=sys.stderr)\n"
        "    sys.exit(2)\n"
        "payload = db.resolve().parent / 'final-write'\n"
        "if payload.exists(): (calls.parent / 'delivered').write_text(payload.read_text())\n"
        "if mode == 'rewrite': (db / 'tasks/.dolt/noms/manifest').write_text(f'synced {count}')\n"
        "if mode == 'hold' and count == 0:\n"
        "    (calls.parent / 'started').touch()\n"
        "    while not (calls.parent / 'release').exists(): time.sleep(0.01)\n"
    )
    tool.chmod(0o755)
    repo.fake_tool(repo.bin_dir / "uv", "")
    (repo.bin_dir / "uv").write_text(f'#!/bin/sh\nshift 3\nexec "{sys.executable}" -m blueprint "$@"\n')
    return database.parent / ".blueprint-sync/embeddeddolt.json"


def _launch_sync(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    argv = ["--timeout", "10", "--backoff", "0.05", *args]
    if "--worker" in args:
        return call(repo, ["blueprint", "task-sync", *argv], lambda: task_sync.main(argv))
    return subprocess.run(
        [sys.executable, "-m", "blueprint", "task-sync", *argv],
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def _sync_state(path: Path, status: str) -> dict[str, object]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("status") == status:
                return dict(state)
        threading.Event().wait(0.01)
    pytest.fail(f"sync never reached {status}: {path.read_text(encoding='utf-8') if path.exists() else 'no status'}")


def _sync_run_worker(repo: Repo) -> subprocess.CompletedProcess[str]:
    return _launch_sync(repo, "--worker", str(repo.root / "sync-worker.json"))


@pytest.mark.parametrize("mode", ["ok", "rewrite"])
def test_sync_skips_unchanged_database_after_fresh_success(repo: Repo, mode: str) -> None:
    state_file = _sync_fixture(repo, mode)
    assert _sync_run_worker(repo).returncode == 0
    succeeded = _sync_state(state_file, "success")
    repo.env["SYNC_WHERE"] = "locked"
    assert _sync_run_worker(repo).returncode == 0
    assert _sync_state(state_file, "success")["last_success"] == succeeded["last_success"]
    assert len((state_file.parent / "calls").read_text().splitlines()) == 1


@pytest.mark.parametrize("filename", ["manifest", "v" * 32])
def test_sync_delivers_local_write_after_fresh_success(repo: Repo, filename: str) -> None:
    state_file = _sync_fixture(repo, "ok")
    assert _sync_run_worker(repo).returncode == 0
    repo.write(f".beads/embeddeddolt/tasks/.dolt/noms/{filename}", "local write")
    repo.write(".beads/final-write", "new task")
    assert _sync_run_worker(repo).returncode == 0
    assert (state_file.parent / "delivered").read_text() == "new task"
    assert len((state_file.parent / "calls").read_text().splitlines()) == 2


def test_sync_skips_when_a_read_only_moved_the_file_times(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "ok")
    assert _sync_run_worker(repo).returncode == 0
    _sync_state(state_file, "success")
    for name in ("manifest", "v" * 32):
        os.utime(repo.root / ".beads/embeddeddolt/tasks/.dolt/noms" / name, (1, 1))
    assert _sync_run_worker(repo).returncode == 0
    assert len((state_file.parent / "calls").read_text().splitlines()) == 1


def test_sync_pulls_again_after_success_is_stale(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "ok")
    assert _sync_run_worker(repo).returncode == 0
    state = _sync_state(state_file, "success")
    state["last_success"] = time.time() - 121
    state_file.write_text(json.dumps(state))
    assert _sync_run_worker(repo).returncode == 0
    assert len((state_file.parent / "calls").read_text().splitlines()) == 2


def test_sync_retries_failure_even_with_a_fresh_prior_success(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "ok")
    assert _sync_run_worker(repo).returncode == 0
    succeeded = _sync_state(state_file, "success")
    stale = {**succeeded, "last_success": time.time() - 121}
    state_file.write_text(json.dumps(stale))
    repo.env["SYNC_MODE"] = "fail"
    assert _sync_run_worker(repo).returncode == 0
    failed = _sync_state(state_file, "failed")
    failed["last_success"] = succeeded["last_success"]
    state_file.write_text(json.dumps(failed))
    repo.env["SYNC_MODE"] = "ok"
    assert _sync_run_worker(repo).returncode == 0
    _sync_state(state_file, "success")
    assert len((state_file.parent / "calls").read_text().splitlines()) == 5


@pytest.mark.parametrize(("filename", "expected"), [(None, 1), ("manifest", 2), ("v" * 32, 2)])
def test_sync_follow_up_skips_only_without_a_local_write(repo: Repo, filename: str | None, expected: int) -> None:
    state_file = _sync_fixture(repo, "hold")
    assert _launch_sync(repo, "--timeout", "10").returncode == 0
    deadline = time.monotonic() + 10
    while not (state_file.parent / "started").exists():
        assert time.monotonic() < deadline, "sync did not start"
        threading.Event().wait(0.01)
    if filename is not None:
        repo.write(f".beads/embeddeddolt/tasks/.dolt/noms/{filename}", "concurrent local write")
        repo.write(".beads/final-write", "task written during sync")
    assert _sync_run_worker(repo).returncode == 0
    assert len((state_file.parent / "calls").read_text().splitlines()) == 1
    (state_file.parent / "release").touch()
    _sync_state(state_file, "success")
    assert len((state_file.parent / "calls").read_text().splitlines()) == expected
    if filename is not None:
        assert (state_file.parent / "delivered").read_text() == "task written during sync"


def test_sync_returns_before_hanging_transport_and_exhausts_bounded_retries(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "hang")
    assert _launch_sync(repo, "--timeout", "2").returncode == 0
    assert not state_file.exists() or json.loads(state_file.read_text(encoding="utf-8"))["status"] == "pending"
    state = _sync_state(state_file, "failed")
    assert "timed out" in str(state["last_failure"])
    assert state["attempt_time"]
    assert len((state_file.parent / "calls").read_text().splitlines()) == 3
    for pid in (state_file.parent / "calls").read_text().splitlines():
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid), 0)
    repo.env["SYNC_MODE"] = "ok"
    assert "failed" in _launch_sync(repo, "--status").stdout
    _sync_state(state_file, "success")


def test_sync_retries_without_another_command_and_preserves_failure_history(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "recover")
    assert _launch_sync(repo).returncode == 0
    state = _sync_state(state_file, "success")
    assert state["last_success"]
    assert state["last_failure"]
    assert len((state_file.parent / "calls").read_text().splitlines()) == 2


def test_concurrent_launches_share_one_worker_for_a_resolved_database(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "hang")
    assert _launch_sync(repo, "--timeout", "2").returncode == 0
    _sync_state(state_file, "pending")
    assert "pending" in _launch_sync(repo, "--status").stdout
    for _ in range(4):
        assert _launch_sync(repo).returncode == 0
    _sync_state(state_file, "failed")
    assert len((state_file.parent / "calls").read_text().splitlines()) == 3


def test_a_launch_during_a_sync_needs_no_locked_database_to_request_another(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "hang")
    assert _launch_sync(repo, "--timeout", "2").returncode == 0
    _sync_state(state_file, "pending")
    repo.env["SYNC_WHERE"] = "locked"
    assert _launch_sync(repo).returncode == 0
    threading.Event().wait(0.5)
    assert "failed" not in _launch_sync(repo, "--status").stdout


def test_conflict_is_visible_and_a_later_launch_recovers(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "fail")
    assert _launch_sync(repo).returncode == 0
    failed = _sync_state(state_file, "failed")
    assert "conflict" in str(failed["last_failure"])
    repo.env["SYNC_MODE"] = "ok"
    assert _launch_sync(repo).returncode == 0
    recovered = _sync_state(state_file, "success")
    assert recovered["last_failure"] == failed["last_failure"]


def test_sync_help_and_unknown_options_do_not_start_transport(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "ok")
    assert "usage:" in _launch_sync(repo, "--help").stdout
    assert _launch_sync(repo, "--unknown").returncode == 2
    assert not state_file.exists()


@pytest.mark.parametrize("hook_id", ["bd-sync-push", "bd-sync-pull"])
def test_git_hooks_return_before_transport_failure(repo: Repo, hook_id: str) -> None:
    state_file = _sync_fixture(repo, "fail")
    hook = next(h for h in hooks_in((RECIPES / "pre-commit-config.yaml").read_text()) if h.id == hook_id)
    done = subprocess.run(
        [*shlex.split(hook.entry), "--backoff", "0"],
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=2,
    )
    assert done.returncode == 0, done.stderr
    assert "conflict" in str(_sync_state(state_file, "failed")["last_failure"])


def test_linked_worktrees_and_database_symlinks_share_the_same_worker(repo: Repo) -> None:
    state_file = _sync_fixture(repo, "hang")
    repo.commit()
    sibling = repo.root.parent / "sibling"
    repo.git("worktree", "add", "-q", str(sibling), "-b", "sibling")
    assert _launch_sync(repo, "--timeout", "2").returncode == 0
    _sync_state(state_file, "pending")
    alias = repo.root.parent / "database-alias"
    alias.symlink_to(state_file.parent.parent / "embeddeddolt", target_is_directory=True)
    env = {**repo.env, "SYNC_DATABASE": str(alias)}
    done = subprocess.run(
        [sys.executable, "-m", "blueprint", "task-sync", "--timeout", "10", "--backoff", "0.05"],
        cwd=sibling,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=2,
    )
    assert done.returncode == 0, done.stderr
    _sync_state(state_file, "failed")
    assert len((state_file.parent / "calls").read_text().splitlines()) == 3


@pytest.mark.parametrize(("host", "event"), [("claude", "SessionStart"), ("claude", "Stop"), ("codex", "SessionStart"), ("codex", "Stop")])
def test_agent_boundaries_deliver_the_last_write_without_git(repo: Repo, host: str, event: str) -> None:
    state_file = _sync_fixture(repo, "ok")
    repo.write(".config/pre-commit-config.yaml", (RECIPES / "pre-commit-config.yaml").read_text())
    repo.write(".codex/hooks.json", "{}\n")
    fixed = row_fixes.apply(repo.root, "hooks.beads-sync", yes=True, env=repo.env)
    assert fixed.applied, fixed.message
    config = repo.root / f".{host}/{'settings' if host == 'claude' else 'hooks'}.json"
    hooks = json.loads(config.read_text())["hooks"]
    command = next(h["command"] for entry in hooks[event] for h in entry["hooks"] if SYNC in h["command"])
    repo.write(".beads/final-write", "last throttled update and close")
    done = subprocess.run(
        [*shlex.split(command), "--timeout", "10", "--backoff", "0"],
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert done.returncode == 0, done.stderr
    if event == "SessionStart":
        assert "pending" in done.stdout
    _sync_state(state_file, "success")
    assert (state_file.parent / "delivered").read_text() == "last throttled update and close"
