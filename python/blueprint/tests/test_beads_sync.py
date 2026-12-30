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

from blueprint import apply as row_fixes

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

SYNC = "blueprint task-sync"


def _sync_fixture(repo: Repo, mode: str) -> Path:
    repo.write(".beads/config.yaml", "no-git-ops: true\n")
    database = repo.root / ".beads/embeddeddolt"
    database.mkdir()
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
    )
    tool.chmod(0o755)
    repo.fake_tool(repo.bin_dir / "uv", "")
    (repo.bin_dir / "uv").write_text(f'#!/bin/sh\nshift 3\nexec "{sys.executable}" -m blueprint "$@"\n')
    return database.parent / ".blueprint-sync/embeddeddolt.json"


def _launch_sync(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "blueprint", "task-sync", "--timeout", "0.3", "--backoff", "0.05", *args],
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
    assert _launch_sync(repo).returncode == 0
    _sync_state(state_file, "pending")
    alias = repo.root.parent / "database-alias"
    alias.symlink_to(state_file.parent.parent / "embeddeddolt", target_is_directory=True)
    env = {**repo.env, "SYNC_DATABASE": str(alias)}
    done = subprocess.run(
        [sys.executable, "-m", "blueprint", "task-sync", "--timeout", "0.3", "--backoff", "0.05"],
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
        [*shlex.split(command), "--timeout", "0.3", "--backoff", "0"],
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=2,
    )
    assert done.returncode == 0, done.stderr
    if event == "SessionStart":
        assert "pending" in done.stdout
    _sync_state(state_file, "success")
    assert (state_file.parent / "delivered").read_text() == "last throttled update and close"
