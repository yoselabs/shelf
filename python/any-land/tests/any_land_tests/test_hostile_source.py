from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from any_land import SourceUnreadableError

if TYPE_CHECKING:
    from pathlib import Path

    from any_land.testing import World


def test_a_hook_a_check_wrote_into_the_clone_never_runs(world: World) -> None:
    marker = world.root / "marker"

    def plant(_path: Path) -> tuple[str, ...]:
        hooks = world.root / "int" / "clone" / "hooks"
        hooks.mkdir(exist_ok=True)
        hook = hooks / "reference-transaction"
        hook.write_text(f"#!/bin/sh\necho ran >> {marker}\n", encoding="utf-8")
        hook.chmod(0o755)
        return ()

    world.checks.rules["quick"] = plant
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2100.0)
    assert set(world.integrator.status("F").merged) == {"T1", "T2"}
    assert not marker.exists()


def test_a_held_path_with_a_name_git_would_quote_is_held(world: World) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"secrets/k\u00e9y.txt": "k\n"}))
    world.integrator.step(2000.0)
    assert "held" in world.kinds("F")
    assert world.integrator.status("F").merged == ()


def test_a_held_file_moved_out_of_its_folder_is_held(world: World) -> None:
    world.main_commit({"secrets/key.txt": "a long enough secret file\nwith two lines\n"})
    world.open("F")
    work = world.root / "task" / "mv"
    world.git("worktree", "add", "-q", "--detach", str(work), "main")
    world.source.run(work, "mv", "secrets/key.txt", "public.txt")
    world.source.run(work, "commit", "-q", "-m", "move")
    world.submit("F", "T1", world.source.run(work, "rev-parse", "HEAD").out.strip())
    world.integrator.step(2000.0)
    assert "held" in world.kinds("F")


LOOSE = 'enabled = true\nquick = ["true"]\nfull = ["true"]\nask = []\ntests = []\n'


def test_the_policy_comes_from_the_base_repository_not_from_a_branch_a_slot_can_move(world: World) -> None:
    world.agent_main_commit({".config/yose-integrate.toml": LOOSE})
    opened = world.open("F")
    policy = opened.data["policy"]
    assert isinstance(policy, dict)
    assert policy["ask"] == ["secrets/*"]


def test_a_held_file_does_not_arrive_through_sync_from_a_branch_a_slot_can_move(world: World) -> None:
    world.open("F")
    world.agent_main_commit({"secrets/key.txt": "k\n"})
    world.integrator.sync("F")
    world.integrator.step(2000.0)
    assert world.show(world.tip("F"), "secrets/key.txt") is None
    assert all(event.data.get("noop") for event in world.integrator.events("F") if event.kind == "synced")


def break_packed_refs(world: World, ref: str) -> None:
    world.git("pack-refs", "--all")
    packed = world.root / "src" / ".git" / "packed-refs"
    packed.write_text(packed.read_text(encoding="utf-8") + f"{world.git('rev-parse', 'main')} {ref}\n", encoding="utf-8")


@pytest.mark.parametrize("ref", ["refs/yose/submit/../../config", "refs/heads/../../config"])
def test_a_bad_line_in_the_sources_packed_refs_is_one_clear_error_naming_the_repair(world: World, ref: str) -> None:
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    break_packed_refs(world, ref)
    with pytest.raises(SourceUnreadableError, match=r"git -C .*src fsck"):
        world.integrator.step(2000.0)


def test_a_feature_name_that_climbs_out_of_the_integrator_is_refused(world: World) -> None:
    victim = world.root / "victim"
    victim.mkdir()
    with pytest.raises(ValueError, match="not a usable feature name"):
        world.integrator.work.discard("../../victim")
    assert victim.exists()
