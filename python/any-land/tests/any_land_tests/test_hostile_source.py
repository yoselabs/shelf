from __future__ import annotations

from typing import TYPE_CHECKING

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
    world.integrator.open_feature("F")
    world.submit("F", "T1", world.task("T1", {"a.txt": "a\n"}))
    world.integrator.step(2000.0)
    world.submit("F", "T2", world.task("T2", {"b.txt": "b\n"}))
    world.integrator.step(2100.0)
    assert set(world.integrator.status("F").merged) == {"T1", "T2"}
    assert not marker.exists()


def test_a_held_path_with_a_name_git_would_quote_is_held(world: World) -> None:
    world.integrator.open_feature("F")
    world.submit("F", "T1", world.task("T1", {"secrets/k\u00e9y.txt": "k\n"}))
    world.integrator.step(2000.0)
    assert "held" in world.kinds("F")
    assert world.integrator.status("F").merged == ()


def test_a_held_file_moved_out_of_its_folder_is_held(world: World) -> None:
    world.main_commit({"secrets/key.txt": "a long enough secret file\nwith two lines\n"})
    world.integrator.open_feature("F")
    work = world.root / "task" / "mv"
    world.git("worktree", "add", "-q", "--detach", str(work), "main")
    world.source.run(work, "mv", "secrets/key.txt", "public.txt")
    world.source.run(work, "commit", "-q", "-m", "move")
    world.submit("F", "T1", world.source.run(work, "rev-parse", "HEAD").out.strip())
    world.integrator.step(2000.0)
    assert "held" in world.kinds("F")
