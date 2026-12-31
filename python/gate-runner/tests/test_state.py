from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING, Protocol

import pytest
from any_lease import Leases
from gate_runner import GateState, Receipts, inputs
from gate_runner.gate_lease import GATE_LEASE, LEASED_ENV
from gate_runner.state import commit_key, common_dir, head_key

if TYPE_CHECKING:
    from pathlib import Path


class Git(Protocol):
    root: Path
    env: dict[str, str]

    def git(self, *args: str) -> str: ...

    def write(self, rel: str, text: str) -> None: ...

    def commit(self, message: str = "c") -> None: ...


@pytest.fixture
def state(repo: Git, tmp_path: Path) -> GateState:
    return GateState(repo.root, Receipts(tmp_path / "receipts.json"), repo.env)


def _green(state: GateState, *, edit: tuple[Git, str] | None = None, gate: str = "check") -> None:
    state.start()
    if edit:
        edit[0].write(edit[1], "edited during the run\n")
    state.passed(gate)


def test_a_clean_tree_that_passed_the_gate_may_skip_it(state: GateState) -> None:
    _green(state)
    assert state.green("check")


def test_a_gate_pass_expires_when_result_settings_change(state: GateState, repo: Git) -> None:
    _green(state)
    repo.env["PYTHONHASHSEED"] = "71"
    assert not state.green("check")


def test_a_tree_checked_dirty_then_committed_whole_is_the_tree_that_passed(repo: Git, state: GateState) -> None:
    repo.write("app.py", "x = 2\n")
    repo.write("new.py", "y = 1\n")
    _green(state)
    repo.commit()
    assert state.green("check")


def test_a_same_size_edit_in_the_same_timestamp_tick_still_counts_as_an_edit(repo: Git, state: GateState) -> None:
    tick = 1_700_000_000_000_000_000
    repo.git("config", "core.trustctime", "false")
    repo.git("config", "core.checkstat", "minimal")
    repo.write("app.py", "x = 1\n")
    os.utime(repo.root / "app.py", ns=(tick, tick))
    repo.git("add", "-A")
    os.utime(repo.root / ".git" / "index", ns=(tick, tick))
    repo.write("app.py", "x = 2\n")
    os.utime(repo.root / "app.py", ns=(tick, tick))
    _green(state)
    repo.commit()
    assert state.green("check")


def test_nothing_is_skipped_before_a_gate_passed(state: GateState) -> None:
    assert not state.green("check")


def test_a_gate_that_never_reached_passed_records_nothing(state: GateState) -> None:
    state.start()
    assert not state.green("check")


def test_a_tree_edited_during_the_run_records_nothing(repo: Git, state: GateState) -> None:
    _green(state, edit=(repo, "app.py"))
    repo.commit()
    assert not state.green("check")


def test_a_dirty_working_tree_is_never_skipped(repo: Git, state: GateState) -> None:
    _green(state)
    repo.write("scratch.py", "z = 1\n")
    assert not state.green("check")


def test_another_commit_runs_the_gate_again(repo: Git, state: GateState) -> None:
    _green(state)
    repo.write("app.py", "x = 3\n")
    repo.commit()
    assert not state.green("check")


def test_a_pass_of_another_gate_does_not_count(state: GateState) -> None:
    _green(state, gate="check-all")
    assert not state.green("check")


def test_a_worktree_shares_the_record_of_its_checkout(repo: Git, tmp_path: Path) -> None:
    receipts = Receipts(tmp_path / "shared.json")
    _green(GateState(repo.root, receipts, repo.env))
    other = tmp_path / "second"
    repo.git("worktree", "add", "-q", "-b", "other", str(other))
    assert GateState(other, receipts, repo.env).green("check")


def test_outside_a_git_repo_nothing_is_recorded_and_nothing_is_skipped(tmp_path: Path) -> None:
    state = GateState(tmp_path, Receipts(tmp_path / "r.json"), {"PATH": os.environ["PATH"]})
    state.start()
    assert not state.passed("check")
    assert not state.green("check")


def _push(repo: Git, receipts: Path, **env: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "gate_runner", "pre-push", "--repo", str(repo.root), "--receipts", str(receipts), "--gate", "check"]
    cmd += ["--", "sh", "-c", "echo gate ran; exit 9"]
    return subprocess.run(cmd, cwd=repo.root, env={**repo.env, **env}, capture_output=True, text=True, check=False)


def _record(repo: Git, receipts: Path, **env: str) -> None:
    for verb in (["start"], ["passed", "--gate", "check"]):
        cmd = [sys.executable, "-m", "gate_runner", verb[0], "--repo", str(repo.root), "--receipts", str(receipts), *verb[1:]]
        subprocess.run(cmd, cwd=repo.root, env={**repo.env, **env}, check=True, capture_output=True)


def test_a_push_reuses_a_check_that_ran_with_another_worker_count(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts, PYTEST_XDIST_AUTO_NUM_WORKERS="3")
    pushed = _push(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_the_push_hook_skips_the_gate_on_a_tree_that_passed_it(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (0, "")
    assert "passed `check`" in pushed.stderr


def test_the_push_hook_runs_the_gate_and_returns_its_exit_code_on_any_doubt(repo: Git, tmp_path: Path) -> None:
    pushed = _push(repo, tmp_path / "r.json")
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_the_push_hook_refuses_a_commit_that_is_not_head(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    old = repo.git("rev-parse", "HEAD")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    _record(repo, receipts)
    pushed = _push(repo, receipts, PRE_COMMIT_TO_REF=old)
    assert (pushed.returncode, pushed.stdout) == (1, "")
    assert "HEAD" in pushed.stderr


def test_the_pushed_ref_comes_from_the_environment_the_state_was_given(repo: Git, tmp_path: Path) -> None:
    receipts = Receipts(tmp_path / "r.json")
    _green(GateState(repo.root, receipts, repo.env))
    assert GateState(repo.root, receipts, {**repo.env, "PRE_COMMIT_TO_REF": repo.git("rev-parse", "HEAD")}).green("check")
    assert not GateState(repo.root, receipts, {**repo.env, "PRE_COMMIT_TO_REF": "0" * 40}).green("check")


def test_a_gate_that_judged_nothing_records_no_pass(state: GateState) -> None:
    state.start()
    state.unjudged("test planned 0 suites")
    assert state.passed("check") is False
    assert not state.green("check")
    assert state.unjudged_reason() == "test planned 0 suites"


def test_overload_cannot_revive_an_older_gate_pass_on_the_next_start(state: GateState) -> None:
    _green(state)
    assert state.green("check")
    state.unjudged("not judged: machine overloaded")
    state.start()
    assert not state.green("check")


def test_an_unjudged_test_runner_blocks_gate_pass_and_pre_push_skip(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    repo.write("gate-inputs.toml", 'test = ["app.py"]\n')
    repo.commit()
    files = inputs.files_of(repo.root, repo.env)
    assert files is not None
    step_key = inputs.step_keys(repo.root, ["test"], files, repo.env)["test"]
    Receipts(receipts).record("step-test", step_key)
    runner = tmp_path / "runner.py"
    runner.write_text(
        "import os\nfrom pathlib import Path\nPath(os.environ['GATE_RUNNER_UNJUDGED']).write_text('not judged: machine overloaded')\n"
    )
    state = GateState(repo.root, Receipts(receipts), repo.env)
    state.start()
    cmd = [
        sys.executable,
        "-m",
        "gate_runner",
        "test",
        "--cwd",
        str(repo.root),
        "--receipts",
        str(receipts),
        "--",
        sys.executable,
        str(runner),
    ]
    result = subprocess.run(cmd, input="tests\tkey\n", text=True, cwd=repo.root, env=repo.env, check=False, capture_output=True)
    assert result.returncode == 0
    assert not Receipts(receipts).has("tests", "key")
    assert not Receipts(receipts).has("step-test", step_key)
    assert not state.passed("check")
    pushed = _push(repo, receipts)
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_the_next_start_clears_an_earlier_unjudged_note(state: GateState) -> None:
    state.start()
    state.unjudged("offline")
    state.passed("check")
    state.start()
    assert state.unjudged_reason() is None
    assert state.passed("check") is True


def _push_with_runner(repo: Git, receipts: Path, **env: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "gate_runner", "pre-push", "--repo", str(repo.root), "--receipts", str(receipts), "--gate", "check"]
    runner = receipts.parent / "step.sh"
    runner.write_text('#!/bin/sh\necho "step $1 ran"\nexit 7\n')
    runner.chmod(0o755)
    cmd += ["--runner", str(runner), "--", "sh", "-c", "echo gate ran; exit 9"]
    leases = {"GATE_LEASE_ROOT": str(receipts.parent / "leases")}
    return subprocess.run(cmd, cwd=repo.root, env={**repo.env, **leases, **env}, capture_output=True, text=True, check=False)


def test_the_push_hook_still_runs_a_step_that_reads_the_commits_when_the_tree_is_green(repo: Git, tmp_path: Path) -> None:
    wide = '[wide]\nsecrets = "change-set: scans the commits since the base"\nspell = "reads-everything: x"\n'
    repo.write(".config/gate-inputs.toml", wide)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "inputs")
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push_with_runner(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    out = pushed.stdout + pushed.stderr
    assert (pushed.returncode, "gate FAIL: secrets" in out, "gate ran" in out, "spell" in out) == (1, True, False, False)


def test_the_push_hook_with_no_commit_reading_step_skips_as_before(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push_with_runner(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_a_gate_that_queued_records_the_tree_it_judged_not_the_tree_before_the_wait(repo: Git, tmp_path: Path) -> None:
    fake = tmp_path / "fake-just"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    env = {k: v for k, v in {**os.environ, **repo.env}.items() if k != LEASED_ENV}
    receipts = tmp_path / "receipts.json"
    gate = ["--repo", str(repo.root), "--receipts", str(receipts)]
    steps = [sys.executable, "-m", "gate_runner", "steps", "--runner", str(fake), "--repo", str(repo.root)]
    steps += ["--lease-root", str(tmp_path / "leases"), "--gate-slots", "1", "--gate-wait", "30", "--all", "a"]
    held = Leases(tmp_path / "leases").acquire(GATE_LEASE, 1, label="another gate")
    subprocess.run([sys.executable, "-m", "gate_runner", "start", *gate], cwd=repo.root, env=env, check=True)
    queued = subprocess.Popen(steps, cwd=repo.root, env=env, stderr=subprocess.PIPE, text=True)
    try:
        assert queued.stderr is not None
        line = queued.stderr.readline()
        while line and "waiting for a gate slot" not in line:
            line = queued.stderr.readline()
        assert line, "the gate ended without waiting for the slot"
        repo.write("edited_while_queued.py", "y = 2\n")
    finally:
        held.release()
    assert queued.wait(timeout=60) == 0
    queued.stderr.close()
    passed = [sys.executable, "-m", "gate_runner", "passed", "--gate", "check", *gate]
    recorded = subprocess.run(passed, cwd=repo.root, env=env, capture_output=True, text=True, check=True)
    assert "nothing recorded" not in recorded.stderr
    repo.commit("the queued edit")
    assert GateState(repo.root, Receipts(receipts), env).green("check")


def test_a_bare_steps_run_notes_no_tree(repo: Git, state: GateState) -> None:
    state.holding(state.noted())
    assert not state.passed("check")


def test_an_edit_after_the_gate_won_its_slot_still_voids_the_pass(repo: Git, state: GateState) -> None:
    state.start()
    entered = state.noted()
    repo.write("before_the_wait_ended.py", "z = 3\n")
    state.holding(entered)
    repo.write("after.py", "w = 4\n")
    assert not state.passed("check")


def test_a_note_another_run_spent_or_rewrote_is_not_replaced_by_a_queued_gate(repo: Git, state: GateState) -> None:
    state.start()
    entered = state.noted()
    assert state.passed("check")
    repo.write("edited.py", "y = 2\n")
    state.holding(entered)
    assert state.noted() is None
    state.start()
    other = state.noted()
    repo.write("later.py", "w = 4\n")
    state.holding(entered)
    assert state.noted() == other


def test_a_nested_steps_run_cannot_refresh_a_note_that_is_already_held(repo: Git, state: GateState) -> None:
    state.start()
    state.holding(state.noted())
    repo.write("edited.py", "y = 2\n")
    state.holding(state.noted())
    assert not state.passed("check")


@pytest.mark.parametrize("local", ["main", "refs/heads/main"])
def test_commit_keys_use_the_named_branch_upstream_and_ignore_checkout_dirt(repo: Git, local: str) -> None:
    repo.git("branch", "base")
    repo.git("branch", "--set-upstream-to=base", "main")
    sha = repo.git("rev-parse", "HEAD")
    expected = head_key(repo.root, repo.env)
    repo.git("checkout", "-qb", "other")
    repo.write("app.py", "x = 2\n")
    repo.commit()
    repo.write("scratch.py", "dirty\n")
    assert commit_key(repo.root, repo.env, sha, local) == expected


def test_a_commit_checked_in_another_worktree_has_a_shared_push_receipt(repo: Git, tmp_path: Path) -> None:
    other = tmp_path / "judged"
    repo.git("worktree", "add", "--detach", str(other), "HEAD")
    shared = common_dir(repo.root, repo.env)
    assert shared is not None
    assert common_dir(other, repo.env) == shared
    receipts = Receipts(shared / "gate-receipts.json")
    state = GateState(other, receipts, repo.env)
    state.start()
    assert state.passed("check")
    sha = repo.git("rev-parse", "HEAD")
    key = commit_key(repo.root, repo.env, sha, "main")
    assert key is not None
    assert receipts.has("gate-check", key)
