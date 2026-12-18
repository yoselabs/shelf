"""Gate state: the tree a gate passed is remembered, so a push does not run the gate again on exactly that content.

A tree is the content `git add -A` would commit (tracked and untracked files, ignored ones left out). The record is a receipt named for the
gate, keyed by the tree and the upstream merge-base; any doubt runs the gate.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING, Protocol

import pytest
from any_lease import Leases
from gate_runner import GateState, Receipts
from gate_runner.gate_lease import GATE_LEASE, LEASED_ENV

if TYPE_CHECKING:
    from pathlib import Path


class Git(Protocol):
    """The throwaway repo `conftest.py` makes."""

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


def test_a_tree_checked_dirty_then_committed_whole_is_the_tree_that_passed(repo: Git, state: GateState) -> None:
    repo.write("app.py", "x = 2\n")
    repo.write("new.py", "y = 1\n")
    _green(state)
    repo.commit()
    assert state.green("check")


def test_a_same_size_edit_in_the_same_timestamp_tick_still_counts_as_an_edit(repo: Git, state: GateState) -> None:
    """Git trusts a file's recorded stat unless the entry is "racily clean" (not older than the index file). The tree comes from a copy of
    the index, and a copy made now looks newer than every entry: an edit that keeps the size and lands in the entry's tick would be missed
    and the wrong tree recorded (seen once in 40 loaded runs, 2026-11-20)."""
    tick = 1_700_000_000_000_000_000
    repo.git("config", "core.trustctime", "false")
    repo.git("config", "core.checkstat", "minimal")  # size and mtime only: the stat a same-tick edit cannot change
    repo.write("app.py", "x = 1\n")
    os.utime(repo.root / "app.py", ns=(tick, tick))
    repo.git("add", "-A")  # the entry now carries the tick
    os.utime(repo.root / ".git" / "index", ns=(tick, tick))  # and the index is no newer than it: racily clean
    repo.write("app.py", "x = 2\n")  # same size
    os.utime(repo.root / "app.py", ns=(tick, tick))
    _green(state)
    repo.commit()
    assert state.green("check")


def test_nothing_is_skipped_before_a_gate_passed(state: GateState) -> None:
    assert not state.green("check")


def test_a_gate_that_never_reached_passed_records_nothing(state: GateState) -> None:
    state.start()  # a failed step stops the gate before `passed`
    assert not state.green("check")


def test_a_tree_edited_during_the_run_records_nothing(repo: Git, state: GateState) -> None:
    _green(state, edit=(repo, "app.py"))
    repo.commit()  # the edited content is what is pushed, and no gate saw it whole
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
    assert GateState(other, receipts, repo.env).green("check")  # the same tree, a different checkout


def test_outside_a_git_repo_nothing_is_recorded_and_nothing_is_skipped(tmp_path: Path) -> None:
    state = GateState(tmp_path, Receipts(tmp_path / "r.json"), {"PATH": os.environ["PATH"]})
    state.start()
    assert not state.passed("check")
    assert not state.green("check")


def _push(repo: Git, receipts: Path, **env: str) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "gate_runner", "pre-push", "--repo", str(repo.root), "--receipts", str(receipts), "--gate", "check"]
    cmd += ["--", "sh", "-c", "echo gate ran; exit 9"]
    return subprocess.run(cmd, cwd=repo.root, env={**repo.env, **env}, capture_output=True, text=True, check=False)


def _record(repo: Git, receipts: Path) -> None:
    for verb in (["start"], ["passed", "--gate", "check"]):
        cmd = [sys.executable, "-m", "gate_runner", verb[0], "--repo", str(repo.root), "--receipts", str(receipts), *verb[1:]]
        subprocess.run(cmd, cwd=repo.root, env=repo.env, check=True, capture_output=True)


def test_the_push_hook_skips_the_gate_on_a_tree_that_passed_it(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (0, "")
    assert "passed `check`" in pushed.stderr


def test_the_push_hook_runs_the_gate_and_returns_its_exit_code_on_any_doubt(repo: Git, tmp_path: Path) -> None:
    pushed = _push(repo, tmp_path / "r.json")
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_the_push_hook_runs_the_gate_when_pushing_a_commit_that_is_not_head(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push(repo, receipts, PRE_COMMIT_TO_REF="0" * 40)
    assert (pushed.returncode, pushed.stdout) == (9, "gate ran\n")


def test_the_pushed_ref_comes_from_the_environment_the_state_was_given(repo: Git, tmp_path: Path) -> None:
    receipts = Receipts(tmp_path / "r.json")
    _green(GateState(repo.root, receipts, repo.env))
    assert GateState(repo.root, receipts, {**repo.env, "PRE_COMMIT_TO_REF": repo.git("rev-parse", "HEAD")}).green("check")
    assert not GateState(repo.root, receipts, {**repo.env, "PRE_COMMIT_TO_REF": "0" * 40}).green("check")


def test_a_gate_that_judged_nothing_records_no_pass(state: GateState) -> None:
    """A step that ran nothing (0 suites planned, a check that could not ask the network) leaves the tree unrecorded."""
    state.start()
    state.unjudged("test planned 0 suites")
    assert state.passed("check") is False
    assert not state.green("check")
    assert state.unjudged_reason() == "test planned 0 suites"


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
    leases = {
        "GATE_LEASE_ROOT": str(receipts.parent / "leases")
    }  # never the real lease: the outer gate holds it, the run would wait for it
    return subprocess.run(cmd, cwd=repo.root, env={**repo.env, **leases, **env}, capture_output=True, text=True, check=False)


def test_the_push_hook_still_runs_a_step_that_reads_the_commits_when_the_tree_is_green(repo: Git, tmp_path: Path) -> None:
    """shelf-duib: commit a secret, commit its removal: the tree is green again, the commits are not, so `secrets` runs on the push."""
    wide = '[wide]\nsecrets = "change-set: scans the commits since the base"\nspell = "reads-everything: x"\n'
    repo.write(".config/gate-inputs.toml", wide)
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "inputs")
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push_with_runner(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    out = pushed.stdout + pushed.stderr
    # the runner fails the step, so the step ran; the gate command and the other wide step did not
    assert (pushed.returncode, "gate FAIL: secrets" in out, "gate ran" in out, "spell" in out) == (1, True, False, False)


def test_the_push_hook_with_no_commit_reading_step_skips_as_before(repo: Git, tmp_path: Path) -> None:
    receipts = tmp_path / "r.json"
    _record(repo, receipts)
    pushed = _push_with_runner(repo, receipts, PRE_COMMIT_TO_REF=repo.git("rev-parse", "HEAD"))
    assert (pushed.returncode, pushed.stdout) == (0, "")


def test_a_gate_that_queued_records_the_tree_it_judged_not_the_tree_before_the_wait(repo: Git, tmp_path: Path) -> None:
    """The incident: a gate noted the tree, queued for tens of minutes, the owner kept editing, and the green pass was never recorded."""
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
        while line and "waiting for a gate slot" not in line:  # EOF: the child ended without queueing, the wait below says why
            line = queued.stderr.readline()
        assert line, "the gate ended without waiting for the slot"
        repo.write("edited_while_queued.py", "y = 2\n")  # the owner edits while the gate waits
    finally:
        held.release()
    assert queued.wait(timeout=60) == 0
    queued.stderr.close()
    passed = [sys.executable, "-m", "gate_runner", "passed", "--gate", "check", *gate]
    recorded = subprocess.run(passed, cwd=repo.root, env=env, capture_output=True, text=True, check=True)
    assert "nothing recorded" not in recorded.stderr
    repo.commit("the queued edit")
    assert GateState(repo.root, Receipts(receipts), repo.env).green("check")


def test_a_bare_steps_run_notes_no_tree(repo: Git, state: GateState) -> None:
    state.holding(state.noted())  # `start` never ran
    assert not state.passed("check")


def test_an_edit_after_the_gate_won_its_slot_still_voids_the_pass(repo: Git, state: GateState) -> None:
    state.start()
    entered = state.noted()
    repo.write("before_the_wait_ended.py", "z = 3\n")
    state.holding(entered)
    repo.write("after.py", "w = 4\n")
    assert not state.passed("check")


def test_a_note_another_run_spent_or_rewrote_is_not_replaced_by_a_queued_gate(repo: Git, state: GateState) -> None:
    """Run A and run B start on one tree; A passes and spends the note while B queues: B must not note a tree for A to record."""
    state.start()
    entered = state.noted()  # B queued with this note
    assert state.passed("check")  # A passed on that tree and spent the note
    repo.write("edited.py", "y = 2\n")
    state.holding(entered)  # B wins the slot: no note to replace
    assert state.noted() is None
    state.start()  # a third run notes the edited tree
    other = state.noted()
    repo.write("later.py", "w = 4\n")
    state.holding(entered)  # B's note is not the third run's: left alone
    assert state.noted() == other


def test_a_nested_steps_run_cannot_refresh_a_note_that_is_already_held(repo: Git, state: GateState) -> None:
    """The outer gate held its slot on tree X; an edit makes Y; a `steps` inside the run must not note Y for the outer `passed`."""
    state.start()
    state.holding(state.noted())  # the outer gate won its slot on X
    repo.write("edited.py", "y = 2\n")
    state.holding(state.noted())  # a nested steps enters with the held note
    assert not state.passed("check")
