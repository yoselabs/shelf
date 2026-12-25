"""The rendered `install` recipe waits for a COMPLETE install: a half-filled `node_modules/` is never taken for one (a2kay PR 179)."""

from __future__ import annotations

import os
import signal
import subprocess
from typing import TYPE_CHECKING

from blueprint import node_gate

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

# `node_modules/` appears at once, the packages (`done`) only at the end: what a real install looks like from outside.
_SLOW_PNPM = """#!/bin/sh
echo run >> "$INSTALL_LOG"
mkdir -p node_modules
rm -f node_modules/done
# The sleeper exists before "started" is said: a test that kills the group on that line can then miss no child. A fork racing
# `killpg` escapes it (about 1 in 15 under load) and holds this script's pipes for the whole sleep.
sleep "${INSTALL_SECONDS:-0}" &
echo started >&2
wait $!
[ -z "${INSTALL_FAILS:-}" ] || exit 3
touch node_modules/done
"""


def _module(repo: Repo, folder: str) -> str:
    """The node steps' recipes as planned, the release forms included (`render` keeps those only for a repo with a release gate)."""
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}package.json", '{"devDependencies":{"vitest":"1","vite":"1"}}')
    repo.write(f"{prefix}pnpm-lock.yaml", "one\n")
    repo.write(f"{prefix}biome.json", "{}")
    repo.write(f"{prefix}vite.config.ts", "")
    repo.declare_module(folder)
    plan = node_gate.plan(repo.root)
    assert plan is not None
    return plan.files[".config/blueprint/node.just" if folder == "." else ".config/blueprint/modules/ui.just"]


def _script(repo: Repo) -> Path:
    body = _module(repo, "ui").split("\ninstall:\n", 1)[1].split("\n\n", 1)[0]
    lines = [line.removeprefix("    ") for line in body.splitlines()]
    (repo.bin_dir / "pnpm").write_text(_SLOW_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    head = ["#!/usr/bin/env bash", "set -euo pipefail", f'cd "{repo.root / "ui"}"']
    return repo.write_executable("install.sh", "\n".join([*head, *lines]) + "\n")


def _start(repo: Repo, script: Path, log: Path, **extra: str) -> subprocess.Popen[str]:
    env = {**repo.env, "INSTALL_LOG": str(log), **extra}
    return subprocess.Popen([str(script)], env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)


def _code(run: subprocess.Popen[str]) -> int:
    run.communicate(timeout=60)
    return run.returncode


def _wait_until_installing(run: subprocess.Popen[str]) -> None:
    """Block until the fake pnpm says `node_modules/` exists; an exit first gives end-of-file, which fails here."""
    assert run.stderr is not None
    assert run.stderr.readline() == "started\n"


def _runs(log: Path) -> int:
    return len(log.read_text(encoding="utf-8").splitlines())


def test_a_caller_arriving_mid_install_waits_for_the_complete_install(repo: Repo, tmp_path: Path) -> None:
    script, log, modules = _script(repo), tmp_path / "log", repo.root / "ui" / "node_modules"
    first = _start(repo, script, log, INSTALL_SECONDS="3")
    _wait_until_installing(first)
    assert _code(_start(repo, script, log)) == 0
    assert (modules / "done").exists()
    assert _code(first) == 0
    assert _runs(log) == 1


def test_a_failed_install_is_redone(repo: Repo, tmp_path: Path) -> None:
    script, log = _script(repo), tmp_path / "log"
    assert _code(_start(repo, script, log, INSTALL_FAILS="1")) == 3
    assert _code(_start(repo, script, log)) == 0
    assert (repo.root / "ui" / "node_modules" / "done").exists()
    assert _runs(log) == 2


def test_a_killed_install_is_redone(repo: Repo, tmp_path: Path) -> None:
    script, log, modules = _script(repo), tmp_path / "log", repo.root / "ui" / "node_modules"
    first = _start(repo, script, log, INSTALL_SECONDS="30")
    _wait_until_installing(first)
    os.killpg(first.pid, signal.SIGKILL)  # the group this test started: the script and its fake pnpm
    first.communicate(timeout=30)
    assert _code(_start(repo, script, log, BLUEPRINT_INSTALL_WAIT="20")) == 0
    assert (modules / "done").exists()
    assert not (repo.root / "ui" / ".node-install.lock").exists()


def test_a_complete_install_is_kept_until_the_lockfile_changes(repo: Repo, tmp_path: Path) -> None:
    script, log = _script(repo), tmp_path / "log"
    assert _code(_start(repo, script, log)) == 0
    assert _code(_start(repo, script, log)) == 0
    assert _runs(log) == 1
    repo.write("ui/pnpm-lock.yaml", "two\n")
    assert _code(_start(repo, script, log)) == 0
    assert _runs(log) == 2


def test_the_release_form_and_the_build_wait_for_the_same_install(repo: Repo) -> None:
    body = _module(repo, "ui")
    assert "\ntest-all: install\n" in body
    assert "\nbuild: install\n" in body


def test_a_flat_folder_release_form_waits_for_the_install(repo: Repo) -> None:
    assert "\nui-test-all: ui-install\n" in _module(repo, ".")
