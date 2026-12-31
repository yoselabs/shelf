from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from blueprint import render

if TYPE_CHECKING:
    from blueprint.testing import Repo

FAKE_PNPM = """#!/bin/sh
echo "$PWD $*" >> "$INSTALL_LOG"
sleep 1
mkdir -p node_modules
"""


def _recipe(repo: Repo, folder: str = "ui") -> Path:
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
    shebang, rest = "#!/usr/bin/env bash\nset -euo pipefail", lines
    cwd = f'cd "{repo.root / folder}"' if folder != "." else "true"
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
    assert runs[0].split(" ", 1)[0].endswith("/ui")
    assert runs[0].endswith("install --frozen-lockfile")
    assert not (repo.root / ".git" / "blueprint-node-install" / "ui" / "lock").exists()
    assert (repo.root / "ui" / "node_modules").is_dir()


def test_the_install_failing_still_releases_the_lock(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text("#!/bin/sh\nexit 3\n")
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    run = _start(repo, script, tmp_path / "log")
    assert _finish(run)[0] == 3
    assert not (repo.root / ".git" / "blueprint-node-install" / "ui" / "lock").exists()


def test_a_lock_whose_owner_is_dead_is_reclaimed(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    dead = subprocess.Popen(["true"])
    dead.wait()
    lock = repo.root / ".git" / "blueprint-node-install" / "ui" / "lock"
    lock.mkdir(parents=True)
    (lock / "pid").write_text(str(dead.pid))
    run = _start(repo, script, tmp_path / "log", BLUEPRINT_INSTALL_WAIT="20")
    assert _finish(run)[0] == 0
    assert (repo.root / "ui" / "node_modules").is_dir()
    assert not lock.exists()


def test_a_lock_held_by_a_live_process_times_out_naming_the_lock_and_its_pid(repo: Repo, tmp_path: Path) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script = _recipe(repo)
    lock = repo.root / ".git" / "blueprint-node-install" / "ui" / "lock"
    lock.mkdir(parents=True)
    (lock / "pid").write_text(str(os.getpid()))
    run = _start(repo, script, tmp_path / "log", BLUEPRINT_INSTALL_WAIT="2")
    code, err = _finish(run)
    assert code != 0
    assert "waited 2s for" in err
    assert str(lock) in err
    assert str(os.getpid()) in err
    assert lock.exists()
    assert not (repo.root / "ui" / "node_modules").exists()


@pytest.mark.parametrize("layout", ["repo", "gitfile", "outside"])
def test_a_folder_at_the_repo_root_installs_there(repo: Repo, tmp_path: Path, layout: str) -> None:
    (repo.bin_dir / "pnpm").write_text(FAKE_PNPM)
    (repo.bin_dir / "pnpm").chmod(0o755)
    script, log = _recipe(repo, "."), tmp_path / "install.log"
    git_dir = repo.root / ".git"
    if layout != "repo":
        git_dir = git_dir.rename(tmp_path / "metadata")
        if layout == "gitfile":
            repo.write(".git", f"gitdir: {git_dir}\n")
    assert _finish(_start(repo, script, log))[0] == 0
    assert Path(log.read_text().split(" ", 1)[0]).resolve() == repo.root.resolve()
    assert not (git_dir / "blueprint-node-install" / "lock").exists()
    assert not list(Path(repo.env["TMPDIR"]).glob("blueprint-node-install-*/*/lock"))


@pytest.mark.parametrize("folder", ["ui", "."])
def test_install_keeps_git_clean_while_the_package_manager_holds_the_lock(repo: Repo, tmp_path: Path, folder: str) -> None:
    script = _recipe(repo, folder)
    repo.write(".gitignore", "node_modules/\n")
    repo.commit()
    repo.write_executable(
        str(repo.bin_dir / "pnpm"),
        '#!/bin/sh\ngit status --porcelain --untracked-files=normal > "$INSTALL_LOG"\n',
    )
    log = tmp_path / "status"
    assert _finish(_start(repo, script, log)) == (0, "")
    assert log.read_text() == ""
    assert repo.git("status", "--porcelain", "--untracked-files=normal") == ""
