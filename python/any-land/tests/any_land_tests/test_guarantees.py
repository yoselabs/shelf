from __future__ import annotations

import os
from typing import TYPE_CHECKING

import process_lock
import pytest

from any_land import FeatureClosedError, NotEnabledError, RoundBusyError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from git_porcelain.real import Done

    from any_land.work import Exempt

from any_land.testing import POLICY, World, make_world, read


def bad_if(name: str, text: str) -> Callable[[Path], tuple[str, ...]]:

    def rule(path: Path) -> tuple[str, ...]:
        return (name,) if any(text in read(path, f) for f in ("a.txt", "b.txt", "app.txt")) else ()

    return rule


def test_g1_red_leaves_the_branch_where_it_was(world: World) -> None:
    world.open("F")
    before = world.tip("F")
    world.checks.rules["quick"] = bad_if("t_bad", "BAD")
    world.submit("F", "T1", world.task("T1", {"a.txt": "BAD\n"}))
    world.integrator.step(2000.0)
    assert world.tip("F") == before
    assert "red" in world.kinds("F")


def test_g2_g3_tip_is_the_checked_commit_with_first_parent_trailers(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    tip = world.tip("F")
    assert world.checks.calls[-1][2] == tip
    message = world.git("-C", str(world.integrator.clone), "log", "-1", "--format=%B", tip) if False else ""
    body = world.integrator.git.run(world.integrator.clone, "log", "-1", "--format=%B", tip).out
    assert "Task: T1" in body
    assert "Integrated-by: yose-integrate" in body
    parents = world.integrator.git.run(world.integrator.clone, "rev-list", "--parents", "-1", tip).out.split()
    assert len(parents) == 3
    assert message == ""


def test_g4_a_pair_that_fails_together_loses_the_later_half(world: World) -> None:
    world.open("F")

    def together(path: Path) -> tuple[str, ...]:
        return ("t_pair",) if read(path, "a.txt") and read(path, "b.txt") else ()

    world.checks.rules["quick"] = together
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2000.0)
    status = world.integrator.status("F")
    assert status.merged == ("T1",)
    assert world.show(status.tip, "b.txt") is None
    reds = [e for e in world.integrator.events("F") if e.kind == "red"]
    assert [e.data["task"] for e in reds] == ["T2"]


def test_g5_a_conflict_returns_a_candidate_and_leaves_the_tip(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"app.txt": "from one\n"}))
    world.integrator.step(2000.0)
    tip = world.tip("F")
    world.submit("F", "T2", world.task("T2", {"app.txt": "from two\n"}))
    world.integrator.step(2100.0)
    assert world.tip("F") == tip
    conflict = next(e for e in world.integrator.events("F") if e.kind == "conflict")
    assert conflict.data["files"] == ["app.txt"]
    ref = world.integrator.candidate_ref("F", "T2")
    candidate = world.integrator.git.commit(ref)
    text = world.show(str(candidate), "app.txt") or ""
    assert "<<<<<<<" in text
    assert world.integrator.candidate("F", "T2") == world.integrator.clone


def test_g6_one_round_takes_every_queued_task_and_a_busy_round_does_nothing(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    events = world.integrator.step(2000.0)
    assert [e.kind for e in events].count("merged") == 2
    assert world.integrator.status("F").queue == ()
    assert world.checks.count("quick") == 1


def test_g7_submitting_twice_is_one_submission_and_a_newer_head_supersedes(world: World) -> None:
    world.open("F")
    sha = world.task("T1", {"a.txt": "a\n"})
    first = world.submit("F", "T1", sha)
    again = world.submit("F", "T1", sha)
    assert first == again
    newer = world.task("T1b", {"a.txt": "b\n"})
    world.submit("F", "T1", newer, n=2)
    assert "superseded" in world.kinds("F")
    world.integrator.step(2000.0)
    assert world.show(world.tip("F"), "a.txt") == "b\n"


def test_g9_complete_needs_a_full_check_receipt_for_the_tips_tree(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    assert not world.integrator.status("F").complete
    world.integrator.step(2000.0 + 1801)
    status = world.integrator.status("F")
    assert status.last_full_green is not None
    assert status.last_full_green.tree == status.tip_tree
    assert status.complete
    assert not world.integrator.status("F", open_tasks=("T2",)).complete


def test_g10_held_paths_are_held_and_test_edits_are_flagged(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"secrets/key.txt": "x\n"}))
    world.submit("F", "T2", world.task("T2", {".config/yose-integrate.toml": "enabled = false\n"}))
    world.submit("F", "T3", world.task("T3", {"tests/test_a.py": "x\n"}))
    world.integrator.step(2000.0)
    held = [e.data["task"] for e in world.integrator.events("F") if e.kind == "held"]
    assert held == ["T1", "T2"]
    merged = next(e for e in world.integrator.events("F") if e.kind == "merged")
    assert merged.data["flags"]


def test_g11_the_failure_report_is_kept_by_reference(world: World) -> None:
    world.open("F")
    world.checks.rules["quick"] = bad_if("t_secret_looking_name", "BAD")
    world.submit("F", "T1", world.task("T1", {"a.txt": "BAD\n"}))
    world.integrator.step(2000.0)
    red = next(e for e in world.integrator.events("F") if e.kind == "red")
    assert "t_secret_looking_name" not in repr(red.data)
    assert "t_secret_looking_name" in (world.integrator.clone.parent / str(red.data["report_ref"])).read_text(encoding="utf-8")


def test_g12_a_failure_that_passes_on_rerun_is_flaky_not_blamed(world: World) -> None:
    world.open("F")
    state = {"n": 0}

    def once(path: Path) -> tuple[str, ...]:
        state["n"] += 1
        return ("t_flaky",) if state["n"] == 1 else ()

    world.checks.rules["quick"] = once
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    assert "flaky" in world.kinds("F")
    assert world.integrator.status("F").merged == ("T1",)


def test_g13_the_integrator_has_no_remote_and_leaves_the_source_alone(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    before = world.git("for-each-ref", "--format=%(refname) %(objectname)")
    world.integrator.step(2000.0)
    assert world.git("for-each-ref", "--format=%(refname) %(objectname)") == before
    assert world.integrator.git.run(world.integrator.clone, "remote").out.strip() == ""


def test_a_break_that_only_the_full_check_sees_is_found_and_blocks_complete(world: World) -> None:
    world.open("F")

    def full_rule(path: Path) -> tuple[str, ...]:
        return ("t_full",) if "x" in read(path, "b.txt") else ()

    world.checks.rules["full"] = full_rule
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.submit("F", "T2", world.task("T2", {"b.txt": "x\n"}))
    world.integrator.step(2100.0)
    world.integrator.step(2100.0 + 1801)
    status = world.integrator.status("F")
    assert status.suspects == ("T2",)
    assert not status.complete
    world.integrator.revert("F", "T2")
    assert "reverted" in world.kinds("F")
    world.integrator.step(2100.0 + 4000)
    assert world.integrator.status("F").complete


def test_revert_is_refused_while_a_merged_dependent_stands(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2000.0)
    events = world.integrator.revert("F", "T1", dependents=("T2",))
    assert events[0].kind == "revert_refused"
    done = world.integrator.revert_with_dependents("F", "T1", ("T2",))
    assert [e.kind for e in done] == ["reverted", "reverted"]


def test_sync_merges_the_base_branch_and_reports_a_conflict(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.main_commit({"c.txt": "c\n"})
    assert world.integrator.status("F").behind == 1
    world.integrator.sync("F")
    world.integrator.step(2100.0)
    assert world.integrator.status("F").behind == 0
    assert "synced" in world.kinds("F")
    world.main_commit({"a.txt": "other\n"})
    world.integrator.sync("F")
    world.integrator.step(2200.0)
    assert "sync_conflict" in world.kinds("F")


def test_a_repository_that_does_not_enable_integration_is_refused(tmp_path: Path) -> None:
    other = make_world(tmp_path, dict(os.environ), policy=b"enabled = false\n")
    with pytest.raises(NotEnabledError):
        other.open("F")


def test_the_interval_and_quiet_rules_decide_when_the_full_check_runs(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.integrator.step(2100.0)
    assert world.checks.count("full") == 0
    world.integrator.step(2000.0 + 1801)
    assert world.checks.count("full") == 1
    world.integrator.step(9999999.0)
    assert world.checks.count("full") == 1


def test_a_second_driver_finding_the_round_lease_busy_is_told_so(world: World) -> None:
    world.open("F")
    lease = process_lock.ProcessLock.acquire_exclusive(world.integrator.root / "round.lock", timeout=0.0)
    try:
        with pytest.raises(RoundBusyError):
            world.integrator.step(2000.0)
    finally:
        lease.release()


def test_closing_a_feature_drops_its_candidates_and_refuses_new_work(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"app.txt": "from one\n"}))
    world.integrator.step(2000.0)
    world.submit("F", "T2", world.task("T2", {"app.txt": "two\n"}))
    world.integrator.step(2100.0)
    assert world.integrator.candidate("F", "T2") is not None
    world.integrator.close_feature("F")
    assert world.integrator.candidate("F", "T2") is None
    with pytest.raises(FeatureClosedError):
        world.integrator.submit("F", "T3", world.task("T3", {"c.txt": "c\n"}), "main", "refs/yose/submit/F/T3/1")


def test_outcome_events_say_which_commit_they_are_about(world: World) -> None:
    world.open("F")
    sha = world.task("T1", {"a.txt": "a\n"})
    world.submit("F", "T1", sha)
    world.submit("F", "T2", world.task("T2", {"secrets/k": "x\n"}), n=1)
    world.integrator.step(2000.0)
    outcomes = [e for e in world.integrator.events("F") if e.kind in {"merged", "held"}]
    heads = {e.data["task"]: e.data["head"] for e in outcomes}
    assert heads["T1"] == sha
    assert heads["T2"] == world.made["T2"]


def _reasons(raw: object) -> list[str]:
    assert isinstance(raw, list)
    items: list[object] = raw
    return [str(reason) for reason in items]


def test_an_exempt_hook_spares_only_the_paths_it_names_and_sees_the_exact_commits(tmp_path: Path) -> None:
    world = make_world(tmp_path, dict(os.environ), policy=POLICY.replace(b'["secrets/*"]', b'["secrets/*", ".config/*"]'))
    seen: list[tuple[str, tuple[str, ...]]] = []

    def exempt(_clone: Path, base: str, head: str, paths: tuple[str, ...]) -> frozenset[str]:
        seen.append((head, paths))
        assert base != head
        return frozenset(path for path in paths if path == ".config/constructs.json")

    world.integrator.set_exempt(exempt)
    world.open("F")
    world.submit("F", "T1", world.task("T1", {".config/constructs.json": "{}\n"}))
    world.submit("F", "T2", world.task("T2", {".config/constructs.json": "{}\n", ".config/other.json": "{}\n"}))
    world.submit("F", "T3", world.task("T3", {".config/yose-integrate.toml": "enabled = false\n"}))
    world.integrator.step(2000.0)
    events = world.integrator.events("F")
    assert [e.data["task"] for e in events if e.kind == "merged"] == ["T1"]
    held = {str(e.data["task"]): _reasons(e.data["reasons"]) for e in events if e.kind == "held"}
    assert set(held) == {"T2", "T3"}
    assert not any("constructs.json" in reason for reason in held["T2"])
    assert any("other.json" in reason for reason in held["T2"])
    assert len(seen) == 3


def _exempt_world(tmp_path: Path) -> World:
    return make_world(tmp_path, dict(os.environ), policy=POLICY.replace(b'["secrets/*"]', b'["secrets/*", ".config/*"]'))


def _faulty(name: str, hook: Exempt) -> Callable[[Path], None]:
    def check(tmp_path: Path) -> None:
        world = _exempt_world(tmp_path / name)
        world.integrator.set_exempt(hook)
        world.open("F")
        world.submit("F", "T1", world.task("T1", {"secrets/key.txt": "x\n"}))
        world.integrator.step(2000.0)
        events = world.integrator.events("F")
        assert [e.data["task"] for e in events if e.kind == "held"] == ["T1"]
        assert not [e for e in events if e.kind == "merged"]
        assert [e for e in events if e.kind == "exempt_ignored"]

    return check


def _raises(_clone: Path, _base: str, _head: str, _paths: tuple[str, ...]) -> frozenset[str]:
    message = "boom"
    raise RuntimeError(message)


def _returning(value: object) -> Exempt:
    def hook(_clone: Path, _base: str, _head: str, _paths: tuple[str, ...]) -> object:
        return value

    return hook


@pytest.mark.parametrize(
    "hook",
    [
        _raises,
        _returning(None),
        _returning("secrets/key.txt"),
        _returning(["secrets/key.txt"]),
        _returning({"secrets/key.txt"}),
        _returning(frozenset({1})),
    ],
    ids=["raises", "none", "string", "list", "plain set", "non-string members"],
)
def test_a_faulty_hook_spares_nothing_and_says_so(tmp_path: Path, hook: Exempt) -> None:
    _faulty("w", hook)(tmp_path)


def test_a_faulty_hook_does_not_stop_the_round_for_other_tasks(tmp_path: Path) -> None:
    world = _exempt_world(tmp_path)
    world.integrator.set_exempt(_raises)
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"secrets/key.txt": "x\n"}))
    world.submit("F", "T2", world.task("T2", {"plain.txt": "x\n"}))
    world.integrator.step(2000.0)
    events = world.integrator.events("F")
    assert [e.data["task"] for e in events if e.kind == "merged"] == ["T2"]
    reasons = [str(e.data["reason"]) for e in events if e.kind == "exempt_ignored"]
    assert reasons
    assert "RuntimeError: boom" in reasons[0]


def test_the_spared_set_cannot_exempt_a_path_that_is_not_in_the_changed_list(tmp_path: Path) -> None:
    world = _exempt_world(tmp_path)
    world.integrator.set_exempt(
        lambda *_a: frozenset({"secrets", "secrets/", "secrets/*", "secrets/key.txt.bak", ".config", "elsewhere.txt"})
    )
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"secrets/key.txt": "x\n"}))
    world.integrator.step(2000.0)
    events = world.integrator.events("F")
    assert [e.data["task"] for e in events if e.kind == "held"] == ["T1"]
    assert not [e for e in events if e.kind == "exempt_ignored"]


def test_a_commit_s_tree_is_asked_of_git_once(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.open("F")
    work = world.integrator.work
    tip = world.tip("F")
    work.trees.clear()
    asked: list[str] = []
    real = work.repo.run

    def counting(cwd: Path, *args: str) -> Done:
        asked.append(" ".join(args))
        return real(cwd, *args)

    monkeypatch.setattr(work.repo, "run", counting)
    assert work.tree(tip) == work.tree(tip)
    assert [a for a in asked if a.startswith("rev-parse") and "^{tree}" in a] == [f"rev-parse {tip}^{{tree}}"]
    assert work.tree("refs/heads/yose/feature/F") == work.tree(tip)
    assert work.tree("refs/heads/yose/feature/F") == work.tree(tip)
    assert len([a for a in asked if "^{tree}" in a]) == 3
