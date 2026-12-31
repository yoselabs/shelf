from __future__ import annotations

import json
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


def _sync_state(path: Path, status: str) -> dict[str, object]:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("status") == status:
                return dict(state)
        threading.Event().wait(0.01)
    pytest.fail(f"sync never reached {status}: {path.read_text(encoding='utf-8') if path.exists() else 'no status'}")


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
