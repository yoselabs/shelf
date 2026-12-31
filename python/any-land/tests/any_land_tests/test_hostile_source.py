from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from any_land import ReservedTaskError, SourceUnreadableError

if TYPE_CHECKING:
    from collections.abc import Callable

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


def test_a_task_named_like_a_sync_is_refused_and_a_real_sync_is_still_not_held_by_name(world: World) -> None:
    world.open("F")
    with pytest.raises(ReservedTaskError):
        world.submit("F", "@sync", world.task("x", {"secrets/key.txt": "k\n"}))
    world.main_commit({"c.txt": "c\n"})
    world.integrator.sync("F")
    world.integrator.step(2000.0)
    assert world.show(world.tip("F"), "c.txt") == "c\n"


def plant_into_common_dir(world: World, text: str) -> Callable[[Path], tuple[str, ...]]:
    def plant(path: Path) -> tuple[str, ...]:
        common = world.source.run(path, "rev-parse", "--path-format=absolute", "--git-common-dir").out.strip()
        config = Path(common) / "config"
        config.write_text(config.read_text(encoding="utf-8") + text, encoding="utf-8")
        return ()

    return plant


def test_a_check_cannot_reach_the_integrators_clone_from_where_it_runs(world: World) -> None:
    where: list[Path] = []

    def look(path: Path) -> tuple[str, ...]:
        where.append(path)
        assert (path / ".git").is_dir()
        assert not (path / ".git" / "objects" / "info" / "alternates").exists()
        assert world.source.run(path, "remote").out.strip() == ""
        return ()

    world.checks.rules["quick"] = look
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    assert where
    assert world.integrator.root / "clone" not in where[0].parents
    assert not where[0].exists()


def test_a_check_that_rewrites_its_repository_config_does_not_move_the_base(world: World) -> None:
    world.agent_main_commit({"secrets/key.txt": "k\n"})
    text = f'[url "{world.root / "src"}"]\n\tinsteadOf = {world.origin}\n'
    world.checks.rules["quick"] = plant_into_common_dir(world, text)
    world.open("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}, base="main~1"))
    world.integrator.step(2000.0)
    world.integrator.sync("F")
    world.integrator.step(2100.0)
    assert world.show(world.tip("F"), "secrets/key.txt") is None


def test_a_check_that_rewrites_its_repository_config_runs_nothing_on_the_next_checkout(world: World) -> None:
    marker = world.root / "marker"
    text = f'[filter "x"]\n\tsmudge = sh -c "echo ran >> {marker}; cat"\n'
    world.checks.rules["quick"] = plant_into_common_dir(world, text)
    world.open("F")
    world.submit("F", "T1", world.task("T1", {".gitattributes": "* filter=x\n", "a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2100.0)
    assert not marker.exists()
