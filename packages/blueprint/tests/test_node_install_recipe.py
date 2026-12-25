"""The rendered `install` recipe, run for real: two concurrent callers install once, the lock never outlives a run (shelf-txwh)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

FAKE_PNPM = """#!/bin/sh
echo "$PWD $*" >> "$INSTALL_LOG"
sleep 1
mkdir -p node_modules
"""


def _recipe(repo: Repo, folder: str = "ui") -> Path:
    """The body of the folder module's rendered `install` recipe, written as the script just would run: in the module's folder."""
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write(f"{prefix}pnpm-lock.yaml", "")
    repo.write(f"{prefix}biome.json", "{}")
    repo.declare_module(folder)
    parts = render.parts(repo.root)
    node = parts[".config/blueprint/modules/ui.just"] if folder != "." else parts[".config/blueprint/node.just"]
    name = "install" if folder != "." else "ui-install"
    body = node.split(f"\n{name}:\n", 1)[1].split("\n\n", 1)[0]
    lines = [line.removeprefix("    ") for line in body.splitlines()]
    shebang, rest = "#!/usr/bin/env bash\nset -euo pipefail", lines  # the recipe is `[script]`: just supplies the interpreter
    cwd = f'cd "{repo.root / folder}"' if folder != "." else "true"  # a module recipe starts in its folder
    return repo.write_executable("install.sh", "\n".join([shebang, cwd, *rest]) + "\n")


def _start(repo: Repo, script: Path, log: Path, **extra: str) -> subprocess.Popen[str]:
    env = {**repo.env, "INSTALL_LOG": str(log), **extra}
    return subprocess.Popen([str(script)], cwd=repo.root, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _finish(run: subprocess.Popen[str]) -> tuple[int, str]:
    _, err = run.communicate(timeout=60)
    return run.returncode, err


def test_two_concurrent_callers_install_once_in_the_folder_and_leave_no_lock(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script, log = _recipe(repo), tmp_path / "install.log"
    first, second = _start(repo, script, log), _start(repo, script, log)
    assert _finish(first) == (0, "")
    assert _finish(second) == (0, "")
    runs = log.read_text().splitlines()
    assert len(runs) == 1
    assert runs[0].split(" ", 1)[0].endswith("/ui")  # the install ran in the folder, not the repo root
    assert runs[0].endswith("install --frozen-lockfile")
    assert not (repo.root / "ui" / ".node-install.lock").exists()
    assert (repo.root / "ui" / "node_modules").is_dir()


def test_the_install_failing_still_releases_the_lock(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text("#!/bin/sh\nexit 3\n")
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    run = _start(repo, script, tmp_path / "log")
    assert _finish(run)[0] == 3
    assert not (repo.root / "ui" / ".node-install.lock").exists()


def test_a_lock_whose_owner_is_dead_is_reclaimed(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    dead = subprocess.Popen(["true"])
    dead.wait()
    lock = repo.root / "ui" / ".node-install.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(dead.pid))
    run = _start(repo, script, tmp_path / "log", BLUEPRINT_INSTALL_WAIT="20")
    assert _finish(run)[0] == 0
    assert (repo.root / "ui" / "node_modules").is_dir()
    assert not lock.exists()


def test_a_lock_held_by_a_live_process_times_out_naming_the_lock_and_its_pid(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    lock = repo.root / "ui" / ".node-install.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))
    run = _start(repo, script, tmp_path / "log", BLUEPRINT_INSTALL_WAIT="2")
    code, err = _finish(run)
    assert code != 0
    assert "waited 2s for" in err  # the limit asked for, not the default 600; `_finish` bounds the run
    assert str(lock) in err
    assert str(os.getpid()) in err
    assert lock.exists()  # a live holder's lock is not ours to delete
    assert not (repo.root / "ui" / "node_modules").exists()


def test_a_folder_at_the_repo_root_installs_there(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script, log = _recipe(repo, "."), tmp_path / "install.log"
    assert _finish(_start(repo, script, log))[0] == 0
    assert Path(log.read_text().split(" ", 1)[0]).resolve() == repo.root.resolve()
    assert not (repo.root / ".node-install.lock").exists()


def test_a_step_waiting_on_a_live_lock_says_it_waits_and_names_the_holder(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    lock = repo.root / "ui" / ".node-install.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))
    run = _start(repo, script, tmp_path / "log", BLUEPRINT_INSTALL_WAIT="3", BLUEPRINT_INSTALL_NOTICE="1")
    code, err = _finish(run)
    assert code != 0
    assert f"install: waiting for {lock}, held by pid {os.getpid()}" in err
