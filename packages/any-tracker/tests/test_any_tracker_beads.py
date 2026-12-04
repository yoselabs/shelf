"""The bd adapter, through the one contract: over beads-client's in-memory bd every commit, over a real bd in the slow lane."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from beads_client import Bd, BdError, BdRun, NewBead
from beads_client.testing import FakeBdRunner

from any_tracker import Item, TrackerError, apply, plan
from any_tracker.beads import BeadsTracker
from any_tracker.testing import Rig, tracker_contract

if TYPE_CHECKING:
    from pathlib import Path

LABEL = "kb"


def rig_over(bd: Bd, other: Bd) -> Rig:
    def claim(task_id: str) -> None:
        other.claim(task_id)

    def note(task_id: str) -> None:
        other.comment(task_id, "a note")

    return Rig(BeadsTracker(bd), LABEL, claim, note)


def test_the_adapter_over_the_in_memory_bd_meets_the_contract() -> None:
    def make() -> Rig:
        fake = FakeBdRunner()
        return rig_over(Bd("sync", exe="bd", run=fake), Bd("someone", exe="bd", run=fake))

    tracker_contract(make)


def test_a_key_held_by_a_task_without_the_label_is_never_duplicated() -> None:
    fake = FakeBdRunner()
    bd = Bd("sync", exe="bd", run=fake)
    bd.create(NewBead("by hand", external_ref="kb:a"))
    with pytest.raises(TrackerError) as refused:
        apply_create(BeadsTracker(bd))
    assert refused.value.kind == "key_held"
    assert len(fake.beads) == 1


def apply_create(tracker: BeadsTracker) -> None:
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,)))


def test_a_second_holder_that_appears_during_a_create_is_closed_and_reported() -> None:
    fake = FakeBdRunner()
    seen = {"lists": 0}

    def racing(argv: list[str], cwd: str | None) -> BdRun:
        out = fake(argv, cwd)
        if argv[3] == "list" and "--external-ref" in argv:
            seen["lists"] += 1
            if seen["lists"] == 1:  # the look before the write finds nothing; then a rival writes first
                fake.beads["rival-1"] = {"id": "rival-1", "title": "rival", "status": "open", "external_ref": "kb:a"}
        return out

    tracker = BeadsTracker(Bd("sync", exe="bd", run=racing))
    with pytest.raises(TrackerError) as refused:
        apply_create(tracker)
    assert (refused.value.kind, refused.value.ids) == ("key_held", ("rival-1",))
    assert [b["status"] for b in fake.beads.values() if b["id"] != "rival-1"] == ["closed"]


def test_the_earliest_of_two_racing_creates_keeps_the_key() -> None:
    fake = FakeBdRunner()
    seen = {"lists": 0}

    def racing(argv: list[str], cwd: str | None) -> BdRun:
        out = fake(argv, cwd)
        if argv[3] == "list" and "--external-ref" in argv:
            seen["lists"] += 1
            if seen["lists"] == 1:  # a rival that is made after ours
                fake.beads["rival-1"] = {"id": "rival-1", "title": "r", "status": "open", "external_ref": "kb:a", "created_at": "z"}
        return out

    made = BeadsTracker(Bd("sync", exe="bd", run=racing)).create(Item("kb:a", "Alpha", "", (LABEL,)))
    assert (fake.beads[made]["status"], fake.beads["rival-1"]["status"]) == ("open", "open")  # the rival's own run closes it


def test_a_claimed_task_closes_over_the_refusal_of_a_non_assignee() -> None:
    fake = FakeBdRunner()
    sync, other = Bd("sync", exe="bd", run=fake), Bd("someone", exe="bd", run=fake)
    tracker = BeadsTracker(sync)
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,)))
    other.claim("fake-1")
    done = apply(tracker, plan([], tracker.list(LABEL)))
    assert [d.line for d in done] == ["close fake-1 kb:a"]
    assert fake.beads["fake-1"]["status"] == "closed"


def test_the_syncs_own_comment_does_not_make_a_task_touched() -> None:
    fake = FakeBdRunner()
    sync, other = Bd("sync", exe="bd", run=fake), Bd("someone", exe="bd", run=fake)
    tracker = BeadsTracker(sync)
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,)))
    tracker.comment(tracker.list(LABEL)[0], "Closed by the sync")
    assert not tracker.list(LABEL)[0].touched
    other.comment("fake-1", "a person wrote this")
    assert tracker.list(LABEL)[0].touched


@pytest.mark.parametrize("version", ["", "not json", "[1]", "[1, 2]", "{}"])
def test_a_version_this_adapter_did_not_write_is_a_tracker_error(version: str) -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,)))
    held = replace(tracker.list(LABEL)[0], version=version)
    with pytest.raises(TrackerError) as refused:
        tracker.close(held, "why")
    assert refused.value.kind == "failed"


@pytest.mark.parametrize("body", ["(no description)", "  (no description)\n"])
def test_a_body_that_is_the_empty_placeholder_is_refused_on_write(body: str) -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    with pytest.raises(TrackerError) as refused:
        tracker.create(Item("kb:a", "Alpha", body, (LABEL,)))
    assert refused.value.kind == "failed"
    assert not fake.beads


def test_the_history_of_an_empty_body_reads_empty() -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,)))
    assert [r.body for r in tracker.history(tracker.list(LABEL)[0])] == [""]


def test_a_bd_failure_is_a_tracker_failure() -> None:
    tracker = BeadsTracker(Bd("sync", exe="bd", run=lambda _a, _c: BdRun(1, "", "database busy"), lock_retries=0))
    with pytest.raises(TrackerError) as failed:
        tracker.list(LABEL)
    assert failed.value.kind == "failed"
    assert isinstance(failed.value.__cause__, BdError)


@pytest.fixture
def real_bd(tmp_path: Path) -> tuple[Bd, Bd]:
    """A strict bd database (validation on) in a temp directory; a write is refused unless `bd where` names it."""
    work = tmp_path / "work"
    work.mkdir()
    env = dict(os.environ)
    for name in [n for n in env if n.startswith(("GIT_", "BEADS_", "BD_"))]:
        del env[name]
    env["HOME"] = str(tmp_path)
    env["GIT_CONFIG_GLOBAL"] = str(tmp_path / "gitconfig")
    git = ["git", "-C", str(work)]
    subprocess.run([*git, "init", "-q"], check=True, env=env, timeout=60)
    ran = subprocess.run(
        ["bd", "init", "--non-interactive", "--skip-hooks", "--prefix", "lane"],
        cwd=work,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ran.returncode == 0, ran.stderr
    for key, value in (("validation.on-create", "error"), ("validation.on-close", "error"), ("create.require-description", "true")):
        strict = subprocess.run(
            ["bd", "config", "set", key, value], cwd=work, env=env, capture_output=True, text=True, timeout=60, check=False
        )
        assert strict.returncode == 0, strict.stderr
    bare = subprocess.run(
        ["bd", "create", "bare", "-t", "task"], cwd=work, env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert bare.returncode != 0, "validation is not live: a bare create was accepted"
    made = subprocess.run(
        ["bd", "create", "canary", "-t", "task", "-d", "a description", "--acceptance", "done when it is", "--json"],
        cwd=work, env=env, capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert made.returncode == 0, made.stderr
    created = json.loads(made.stdout)
    canary = (created[0] if isinstance(created, list) else created)["id"]
    terse = subprocess.run(
        ["bd", "close", canary, "-r", "done"], cwd=work, env=env, capture_output=True, text=True, timeout=60, check=False
    )
    assert terse.returncode != 0, "validation is not live: a terse close reason was accepted"
    bd = Bd("sync", str(work), env=env, timeout=60)
    where = json.loads(
        subprocess.run(["bd", "where", "--json"], cwd=work, env=env, capture_output=True, text=True, timeout=60, check=True).stdout
    )
    assert where["path"].startswith(str(tmp_path)), f"bd would write outside the temp directory: {where['path']}"
    bd.check_version()
    return bd, Bd("someone", str(work), env=env, timeout=60)


@pytest.mark.slow(budget=120, reason="a real bd database: every call starts the bd process, about a second each")
def test_a_real_bd_meets_the_contract(real_bd: tuple[Bd, Bd]) -> None:
    bd, other = real_bd
    tracker_contract(lambda: rig_over(bd, other))


@pytest.mark.slow(budget=60, reason="a real bd database: every call starts the bd process, about a second each")
def test_a_real_bd_settles_a_plan_with_text_bd_may_reshape(real_bd: tuple[Bd, Bd]) -> None:
    bd, _ = real_bd
    tracker = BeadsTracker(bd)
    items = [
        Item("kb:x", "Title with: colon", "  lead\n\n- list\n\n```\ncode\n```\n\ntrailing  \n\n", (LABEL,)),
        Item("kb:y", "Empty body", "", (LABEL,)),
    ]
    apply(tracker, plan(items, tracker.list(LABEL)))
    assert not plan(items, tracker.list(LABEL))
