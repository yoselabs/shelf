from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Protocol

import pytest
from gate_runner.steps import run_steps


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...


HERE = Path(__file__).parent
HOOK = {
    "PRE_COMMIT": "1",
    "PRE_COMMIT_TO_REF": "0" * 39 + "1",
    "PRE_COMMIT_FROM_REF": "0" * 40,
    "GATE_FAIL_FAST": "1",
    "GATE_SLOTS": "0",
}

LOCATION = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_PREFIX",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_IMPLICIT_WORK_TREE",
)


@pytest.mark.parametrize("entry", ["pre-push", "steps", "test", "test-series"])
def test_every_command_starts_children_without_git_location(tmp_path: Path, entry: str) -> None:
    runner = tmp_path / "probe"
    runner.write_text(
        f"#!{sys.executable}\nimport os\n"
        f"assert not set({LOCATION!r}).intersection(os.environ)\n"
        "assert os.environ['GIT_CONFIG_COUNT'] == '1'\n"
        "assert os.environ['GIT_CONFIG_KEY_0'] == 'user.name'\n"
        "assert os.environ['GIT_CONFIG_VALUE_0'] == 'isolated'\n"
    )
    runner.chmod(0o755)
    env = {
        **os.environ,
        **dict.fromkeys(LOCATION, str(tmp_path / "unused")),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "user.name",
        "GIT_CONFIG_VALUE_0": "isolated",
    }
    args = ["test", "--receipts", str(tmp_path / "receipts"), "--slots", "1", "--", str(runner)]
    if entry == "pre-push":
        args = [entry, "--", str(runner)]
    elif entry == "steps":
        args = [entry, "--all", "--gate-slots", "0", "--runner", str(runner), "probe"]
    plan = json.dumps([{"argv": args, "plan": "suite\tkey\n"}]) if entry == "test-series" else "suite\tkey\n"
    if entry == "test-series":
        args = [entry]
    done = subprocess.run(
        [sys.executable, "-m", "gate_runner", *args],
        cwd=tmp_path,
        env=env,
        input=plan,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("entry", ["pre-push", "steps"])
def test_git_in_a_step_cannot_change_the_linked_worktrees_repository(tmp_path: Path, repo: Git, entry: str) -> None:
    remote = tmp_path / "remote.git"
    repo.git("init", "--bare", str(remote))
    repo.git("branch", "victim")
    linked = tmp_path / "linked"
    repo.git("worktree", "add", "-b", "linked", str(linked))
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    runner = tmp_path / "runner"
    runner.write_text(
        f"#!{sys.executable}\n"
        "import subprocess\n"
        f"from pathlib import Path\np = Path({str(scratch)!r})\n"
        "def git(*args):\n"
        "    return subprocess.run(['git', *args], cwd=p, check=True)\n"
        "git('init', '-q')\n"
        "git('config', 'user.name', 'x')\n"
        "subprocess.run(['git', 'branch', '-D', 'victim'], cwd=p, check=False)\n"
        "git('commit', '--allow-empty', '-qm', 'scratch')\n"
    )
    runner.chmod(0o755)
    command = [sys.executable, "-m", "gate_runner", "steps", "--all", "--gate-slots", "0", "--runner", str(runner), "probe"]
    before = (repo.git("config", "--local", "--list"), repo.git("show-ref"), repo.git("rev-parse", "HEAD"))
    env = {**repo.env, "GATE_LOG_ROOT": str(tmp_path / "logs"), "GATE_LEASE_ROOT": str(tmp_path / "leases")}
    if entry == "pre-push":
        hook = repo.root / ".git" / "hooks" / "pre-push"
        hook.write_text(
            '#!/bin/sh\ntest -n "$GIT_DIR" || exit 99\nexec '
            + shlex.join([sys.executable, "-m", "gate_runner", "pre-push", "--", *command])
            + "\n"
        )
        hook.chmod(0o755)
        done = subprocess.run(
            ["git", "push", str(remote), "HEAD:refs/heads/linked"], cwd=linked, env=env, capture_output=True, text=True, check=False
        )
    else:
        done = subprocess.run(
            command,
            cwd=linked,
            env={**env, "GIT_DIR": repo.git("-C", str(linked), "rev-parse", "--absolute-git-dir")},
            capture_output=True,
            text=True,
            check=False,
        )
    after = (repo.git("config", "--local", "--list"), repo.git("show-ref"), repo.git("rev-parse", "HEAD"))
    assert after == before, done.stdout + done.stderr
    assert done.returncode == 0, done.stdout + done.stderr
    assert (scratch / ".git").is_dir()


@pytest.mark.parametrize("opens", ["", "opens"])
def test_steps_drop_inherited_pythonpath_before_adding_their_own(tmp_path: Path, opens: str) -> None:
    runner = tmp_path / "runner"
    runner.write_text('#!/bin/sh\nprintf "%s" "${PYTHONPATH-unset}"\n')
    runner.chmod(0o755)
    folder = tmp_path / opens if opens else None
    report = run_steps(["typecheck"], env={**os.environ, "PYTHONPATH": "/harness"}, runner=str(runner), opens=folder)
    assert report.steps[0].returncode == 0
    assert report.steps[0].log == (str(folder) if folder else "unset")


def test_a_test_starts_outside_the_checkout_that_runs_the_suite() -> None:
    assert subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, check=False).returncode != 0


@pytest.mark.slow(budget=90, reason="a whole pytest session in a subprocess: 8 s alone, 38 s at load 14 (shelf-2rdv)")
def test_the_golden_inputs_tests_pass_under_a_pre_push_hooks_environment() -> None:
    target = f"{HERE / 'test_inputs.py'}::test_a_skipped_step_names_its_receipt"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider", "-p", "no:xdist", target],
        env={**os.environ, **HOOK, "GATE_RUNNER_LEASED": str(os.getpid())},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout[-1500:]
