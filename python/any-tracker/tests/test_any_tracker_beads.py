from __future__ import annotations

import json
import os
import subprocess
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from beads_client import Bd, BdError, BdRun, NewBead
from beads_client.testing import FakeBdRunner

from any_tracker import Close, Held, Item, TrackerError, apply, plan
from any_tracker.beads import BeadsTracker
from any_tracker.graph_testing import (
    GraphRig,
    graph_claim_contract,
    graph_contract,
    graph_finish_contract,
    graph_park_contract,
    graph_shape_contract,
    graph_unpark_contract,
)
from any_tracker.testing import (
    DispatchRig,
    FakeDispatch,
    FakeTracker,
    Rig,
    dispatch_contract,
    tracker_contract,
)

if TYPE_CHECKING:
    from collections.abc import Callable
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
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))


def test_a_second_holder_that_appears_during_a_create_is_closed_and_reported() -> None:
    fake = FakeBdRunner()
    seen = {"lists": 0}

    def racing(argv: list[str], cwd: str | None) -> BdRun:
        out = fake(argv, cwd)
        if argv[3] == "list" and "--external-ref" in argv:
            seen["lists"] += 1
            if seen["lists"] == 1:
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
            if seen["lists"] == 1:
                fake.beads["rival-1"] = {"id": "rival-1", "title": "r", "status": "open", "external_ref": "kb:a", "created_at": "z"}
        return out

    made = BeadsTracker(Bd("sync", exe="bd", run=racing)).create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))
    assert (fake.beads[made]["status"], fake.beads["rival-1"]["status"]) == ("open", "open")


def test_a_claimed_task_closes_over_the_refusal_of_a_non_assignee() -> None:
    fake = FakeBdRunner()
    sync, other = Bd("sync", exe="bd", run=fake), Bd("someone", exe="bd", run=fake)
    tracker = BeadsTracker(sync)
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))
    other.claim("fake-1")
    done = apply(tracker, plan([], tracker.list(LABEL)))
    assert [d.line for d in done] == ["close fake-1 kb:a"]
    assert fake.beads["fake-1"]["status"] == "closed"


def test_the_syncs_own_comment_does_not_make_a_task_touched() -> None:
    fake = FakeBdRunner()
    sync, other = Bd("sync", exe="bd", run=fake), Bd("someone", exe="bd", run=fake)
    tracker = BeadsTracker(sync)
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))
    tracker.comment(tracker.list(LABEL)[0], "Closed by the sync")
    assert not tracker.list(LABEL)[0].touched
    other.comment("fake-1", "a person wrote this")
    assert tracker.list(LABEL)[0].touched


@pytest.mark.parametrize("version", ["", "not json", "[1]", "[1, 2]", "{}"])
def test_a_version_this_adapter_did_not_write_is_a_tracker_error(version: str) -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))
    held = replace(tracker.list(LABEL)[0], version=version)
    with pytest.raises(TrackerError) as refused:
        tracker.close(held, "why")
    assert refused.value.kind == "failed"


@pytest.mark.parametrize("body", ["(no description)", "  (no description)\n"])
def test_a_body_that_is_the_empty_placeholder_is_refused_on_write(body: str) -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    with pytest.raises(TrackerError) as refused:
        tracker.create(Item("kb:a", "Alpha", body, (LABEL,), acceptance="alpha holds"))
    assert refused.value.kind == "failed"
    assert not fake.beads


def test_the_history_of_an_empty_body_reads_empty() -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    tracker.create(Item("kb:a", "Alpha", "", (LABEL,), acceptance="alpha holds"))
    assert [r.body for r in tracker.history(tracker.list(LABEL)[0])] == [""]


def test_the_acceptance_is_written_on_create_and_rewrite_and_read_back_into_the_fingerprint() -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    items = [Item("kb:a", "Alpha", "body", (LABEL,), acceptance="alpha holds\n- one")]
    apply(tracker, plan(items, tracker.list(LABEL)))
    assert fake.beads["fake-1"]["acceptance_criteria"] == "alpha holds\n- one"
    assert not plan(items, tracker.list(LABEL))
    changed = [replace(items[0], acceptance="alpha really holds")]
    apply(tracker, plan(changed, tracker.list(LABEL)))
    assert fake.beads["fake-1"]["acceptance_criteria"] == "alpha really holds"
    assert not plan(changed, tracker.list(LABEL))
    assert [r.acceptance for r in tracker.history(tracker.list(LABEL)[0])] == ["alpha holds\n- one", "alpha really holds"]


def test_a_task_with_the_old_constant_acceptance_is_rewritten_once_then_settles() -> None:
    fake = FakeBdRunner()
    bd = Bd("sync", exe="bd", run=fake)
    bd.create(
        NewBead("Alpha", description="body", acceptance_criteria="The work this task names is done.", labels=(LABEL,), external_ref="kb:a")
    )
    tracker = BeadsTracker(bd)
    items = [Item("kb:a", "Alpha", "body", (LABEL,), acceptance="alpha holds")]
    assert [type(s).__name__ for s in plan(items, tracker.list(LABEL)).steps] == ["Rewrite"]
    apply(tracker, plan(items, tracker.list(LABEL)))
    assert not plan(items, tracker.list(LABEL))


def test_a_done_item_equal_to_its_task_closes_bare_and_a_changed_one_refreshes_first() -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    owed = Item("kb:a", "Alpha", "body", (LABEL,), acceptance="alpha holds")
    apply(tracker, plan([owed], []))
    done = replace(owed, owed=False)
    [bare] = plan([done], tracker.list(LABEL)).steps
    assert isinstance(bare, Close)
    assert bare.refresh is None
    fresh = replace(done, acceptance="alpha holds, finally")
    apply(tracker, plan([fresh], tracker.list(LABEL)))
    assert (fake.beads["fake-1"]["acceptance_criteria"], fake.beads["fake-1"]["status"]) == ("alpha holds, finally", "closed")


def test_a_bd_failure_is_a_tracker_failure() -> None:
    tracker = BeadsTracker(Bd("sync", exe="bd", run=lambda _a, _c: BdRun(1, "", "database busy"), lock_retries=0))
    with pytest.raises(TrackerError) as failed:
        tracker.list(LABEL)
    assert failed.value.kind == "failed"
    assert isinstance(failed.value.__cause__, BdError)


@pytest.fixture
def real_bd(tmp_path: Path) -> tuple[Bd, Bd]:
    work = tmp_path / "work"
    work.mkdir()
    env = dict(os.environ)
    for name in [n for n in env if n.startswith(("GIT_", "BEADS_", "BD_"))]:
        del env[name]
    env["GOMAXPROCS"] = "2"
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


def test_a_real_bd_meets_the_contract(real_bd: tuple[Bd, Bd]) -> None:
    bd, other = real_bd
    tracker_contract(lambda: rig_over(bd, other))


def test_a_real_bd_settles_a_plan_with_text_bd_may_reshape(real_bd: tuple[Bd, Bd]) -> None:
    bd, _ = real_bd
    tracker = BeadsTracker(bd)
    items = [
        Item(
            "kb:x",
            "Title with: colon",
            "  lead\n\n- list\n\n```\ncode\n```\n\ntrailing  \n\n",
            (LABEL,),
            acceptance="  x holds:\n- one\n- two\n\n",
        ),
        Item("kb:y", "Empty body", "", (LABEL,), acceptance="y holds"),
    ]
    apply(tracker, plan(items, tracker.list(LABEL)))
    assert not plan(items, tracker.list(LABEL))


def test_a_real_bd_writes_a_real_acceptance_on_create_and_rewrite_and_reads_it_back(real_bd: tuple[Bd, Bd]) -> None:
    bd, _ = real_bd
    tracker = BeadsTracker(bd)
    items = [Item("kb:a", "Alpha", "body", (LABEL,), acceptance="  alpha holds:\n- one\n- two\n\n")]
    apply(tracker, plan(items, tracker.list(LABEL)))
    assert not plan(items, tracker.list(LABEL))
    changed = [replace(items[0], acceptance="alpha holds, and so does its docs")]
    assert [type(s).__name__ for s in plan(changed, tracker.list(LABEL)).steps] == ["Rewrite"]
    apply(tracker, plan(changed, tracker.list(LABEL)))
    assert not plan(changed, tracker.list(LABEL))
    assert [r.acceptance for r in tracker.history(tracker.list(LABEL)[0])][-1] == "alpha holds, and so does its docs"


def test_a_real_bd_closes_a_done_item_equal_to_its_task_with_no_refresh(real_bd: tuple[Bd, Bd]) -> None:
    bd, _ = real_bd
    tracker = BeadsTracker(bd)
    owed = Item("kb:a", "Alpha", "body", (LABEL,), acceptance="  alpha holds:\n- one\n")
    apply(tracker, plan([owed], tracker.list(LABEL)))
    [step] = plan([replace(owed, owed=False)], tracker.list(LABEL)).steps
    assert isinstance(step, Close)
    assert step.refresh is None
    apply(tracker, plan([replace(owed, owed=False)], tracker.list(LABEL)))
    assert tracker.list(LABEL)[0].closed


class LeasedBd:
    def __init__(self) -> None:
        self.fake = FakeBdRunner()
        self.dark = False
        self.processes = 0

    def expire(self, bead_id: str) -> None:
        self.fake.beads[bead_id]["lease_expires_at"] = "2000-01-01T00:00:00Z"

    def __call__(self, argv: list[str], cwd: str | None) -> BdRun:
        self.processes += 1
        actor, verb, rest = argv[2], argv[3], argv[4:-1]
        if verb in {"ready", "heartbeat", "unclaim", "reclaim"} and self.dark:
            return BdRun(1, "", "dolt server unavailable")
        handler = {"ready": self._ready, "heartbeat": self._heartbeat, "unclaim": self._unclaim, "reclaim": self._reclaim}.get(verb)
        if handler is not None:
            return handler(actor, rest)
        out = self.fake(argv, cwd)
        if verb == "update" and "--claim" in rest and out.code == 0:
            self.fake.beads[rest[0]]["lease_expires_at"] = "2999-01-01T00:00:00Z"
        return out

    def _ready(self, _actor: str, rest: list[str]) -> BdRun:
        label = rest[rest.index("--label") + 1] if "--label" in rest else ""
        rows = [
            self.fake.beads[i] | {"comment_count": 0}
            for i, r in self.fake.beads.items()
            if r["status"] == "open"
            and not self._blocked(i)
            and (not label or (isinstance(r.get("labels"), list) and label in r["labels"]))
        ]
        return BdRun(0, json.dumps(rows) if rows else "", "")

    def _blocked(self, bead_id: str) -> bool:
        return any(kind == "blocks" and self.fake.beads[other]["status"] != "closed" for other, kind in self.fake.edges.get(bead_id, []))

    def _heartbeat(self, actor: str, rest: list[str]) -> BdRun:
        row = self.fake.beads.get(rest[0])
        if row is None or row["status"] != "in_progress" or row.get("assignee") != actor:
            return BdRun(1, "", f"cannot heartbeat {rest[0]}: not held by {actor}")
        row["lease_expires_at"] = "2999-01-01T00:00:00Z"
        return BdRun(0, json.dumps([row]), "")

    def _unclaim(self, _actor: str, rest: list[str]) -> BdRun:
        row = self.fake.beads[rest[0]]
        want = rest[rest.index("--if-assignee") + 1]
        if row.get("assignee") != want:
            return BdRun(13, "", f"assignee mismatch: {rest[0]} is held by {row.get('assignee')!r}")
        row.update(assignee="", status="open", lease_expires_at="")
        return BdRun(0, json.dumps([row]), "")

    def _reclaim(self, _actor: str, rest: list[str]) -> BdRun:
        wanted = rest[rest.index("--id") + 1]
        row = self.fake.beads[wanted]
        lapsed = row["status"] == "in_progress" and str(row.get("lease_expires_at", "")).startswith("2000")
        if lapsed:
            row.update(assignee="", status="open", lease_expires_at="")
        return BdRun(0, json.dumps({"reclaimed": [{"id": wanted}] if lapsed else []}), "")


def test_the_beads_dispatch_meets_the_contract() -> None:
    def make() -> DispatchRig:
        leased = LeasedBd()
        run = leased
        mine, theirs = Bd("w1", exe="bd", run=run), Bd("w2", exe="bd", run=run)
        admin = Bd("sync", exe="bd", run=run)

        def go_dark() -> None:
            leased.dark = True

        return DispatchRig(BeadsTracker(admin), BeadsTracker(mine), BeadsTracker(theirs), LABEL, ("w1", "w2"), leased.expire, go_dark)

    dispatch_contract(make)


def test_the_fake_dispatch_meets_the_contract() -> None:
    def make() -> DispatchRig:
        fake = FakeTracker()
        dispatch = FakeDispatch(fake)

        def go_dark() -> None:
            dispatch.down = True

        return DispatchRig(fake, dispatch, dispatch, LABEL, ("w1", "w2"), dispatch.expire, go_dark)

    dispatch_contract(make)


def test_a_tracker_claims_only_as_the_actor_it_runs_as() -> None:
    tracker = BeadsTracker(Bd("w1", exe="bd", run=LeasedBd()))
    held = Held("x-1", "k:a", "f")
    with pytest.raises(TrackerError) as refused:
        tracker.claim(held, "w2")
    assert refused.value.kind == "failed"


def test_the_beads_graph_meets_the_contract() -> None:
    def make() -> GraphRig:
        leased = LeasedBd()
        mine, theirs = BeadsTracker(Bd("w1", exe="bd", run=leased)), BeadsTracker(Bd("w2", exe="bd", run=leased))
        admin = BeadsTracker(Bd("sync", exe="bd", run=leased))
        return GraphRig(admin, mine, theirs, mine, LABEL, ("w1", "w2"), leased.expire)

    graph_contract(make)


def test_children_never_inherit_the_parents_label() -> None:
    fake = FakeBdRunner()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=fake))
    tracker.create(Item("f:1", "Feature", "", ("feature",), acceptance="holds"))
    tracker.create(Item("f:1/a", "A", "", (LABEL,), acceptance="a holds", parent="f:1"))
    assert [h.key for h in tracker.list("feature")] == ["f:1"]
    assert [h.key for h in tracker.children("f:1")] == ["f:1/a"]


def test_a_need_outside_the_parent_or_a_missing_parent_is_refused() -> None:
    tracker = BeadsTracker(Bd("sync", exe="bd", run=FakeBdRunner()))
    for key in ("f:1", "f:2"):
        tracker.create(Item(key, key, "", ("feature",), acceptance="holds"))
    tracker.create(Item("f:1/a", "A", "", (LABEL,), acceptance="holds", parent="f:1"))
    for bad in (
        Item("f:2/b", "B", "", (LABEL,), acceptance="holds", parent="f:2", needs=("f:1/a",)),
        Item("f:3/b", "B", "", (LABEL,), acceptance="holds", parent="f:3"),
    ):
        with pytest.raises(TrackerError) as refused:
            tracker.create(bad)
        assert refused.value.kind == "failed"


def test_children_of_an_unknown_parent_is_a_failure_not_an_empty_feature() -> None:
    with pytest.raises(TrackerError) as refused:
        BeadsTracker(Bd("sync", exe="bd", run=FakeBdRunner())).children("f:9")
    assert refused.value.kind == "failed"


def real_graph_rig(real_bd: tuple[Bd, Bd]) -> GraphRig:
    bd, other = real_bd
    admin = BeadsTracker(bd)
    return GraphRig(admin, admin, BeadsTracker(other), admin, LABEL, (bd.actor, other.actor), None)


def test_a_real_bd_meets_the_graph_shape_contract(real_bd: tuple[Bd, Bd]) -> None:
    graph_shape_contract(lambda: real_graph_rig(real_bd))


def test_a_real_bd_meets_the_graph_claim_contract(real_bd: tuple[Bd, Bd]) -> None:
    graph_claim_contract(lambda: real_graph_rig(real_bd))


def test_a_real_bd_meets_the_graph_park_contract(real_bd: tuple[Bd, Bd]) -> None:
    graph_park_contract(lambda: real_graph_rig(real_bd))


def test_a_real_bd_meets_the_graph_unpark_contract(real_bd: tuple[Bd, Bd]) -> None:
    graph_unpark_contract(lambda: real_graph_rig(real_bd))


def test_a_real_bd_meets_the_graph_finish_contract(real_bd: tuple[Bd, Bd]) -> None:
    graph_finish_contract(lambda: real_graph_rig(real_bd))


MOST_PROCESSES = 60


@pytest.mark.parametrize(
    "contract", [graph_shape_contract, graph_claim_contract, graph_park_contract, graph_unpark_contract, graph_finish_contract]
)
def test_each_graph_contract_starts_few_bd_processes(contract: Callable[[Callable[[], GraphRig]], None]) -> None:
    leased = LeasedBd()

    def make() -> GraphRig:
        admin = BeadsTracker(Bd("sync", exe="bd", run=leased))
        return GraphRig(
            admin,
            BeadsTracker(Bd("w1", exe="bd", run=leased)),
            BeadsTracker(Bd("w2", exe="bd", run=leased)),
            admin,
            LABEL,
            ("w1", "w2"),
            None,
        )

    contract(make)
    assert leased.processes <= MOST_PROCESSES


def test_reading_the_children_costs_the_same_few_bd_processes_whatever_their_number() -> None:
    leased = LeasedBd()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=leased))
    tracker.create(Item("f:1", "Feature", "", ("feature",), acceptance="holds"))
    for n in range(8):
        tracker.create(Item(f"f:1/{n}", f"T{n}", "", (LABEL,), acceptance="holds", parent="f:1", needs=(f"f:1/{n - 1}",) if n else ()))
    before = leased.processes
    assert len(tracker.children("f:1")) == 8
    assert leased.processes - before <= 3


def test_claiming_a_task_reads_it_once_before_the_claim() -> None:
    leased = LeasedBd()
    tracker = BeadsTracker(Bd("sync", exe="bd", run=leased))
    tracker.create(Item("f:1", "Feature", "", ("feature",), acceptance="holds"))
    tracker.create(Item("f:1/a", "A", "", (LABEL,), acceptance="holds", parent="f:1"))
    [task] = tracker.children("f:1")
    before = leased.processes
    tracker.claim(task, "sync")
    assert leased.processes - before <= 2
