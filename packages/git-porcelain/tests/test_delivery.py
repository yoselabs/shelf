"""The delivery rule where one contract scenario cannot reach: a race between the read and the push, and a refusing remote."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from git_porcelain import AtBase, Delivered, DeliveryHow, Moved, Refused
from git_porcelain.delivery import deliver
from git_porcelain.testing import FakeRemote, FakeRepo, FakeWorktree

if TYPE_CHECKING:
    from git_porcelain import PushResult, Sha


@dataclass
class World:
    remote: FakeRemote
    wt: FakeWorktree
    base: str
    work: str


def _world(tmp_path: Path) -> World:
    remote = FakeRemote(str(tmp_path / "o.git"))
    remote.advance("main", {"a.txt": "1"})
    repo = FakeRepo.clone(remote, tmp_path / "r")
    wt = repo.worktree(repo.path)
    base = str(repo.history(["HEAD"], limit=1)[0].sha)
    wt.write_file("f.txt", "f")
    wt.record("work", paths="own")
    return World(remote, wt, base, str(repo.history(["HEAD"], limit=1)[0].sha))


class Racing(FakeWorktree):
    """The remote's branch moves under the first ``races`` pushes: someone else landed between the read and the push."""

    races = 0
    pushes = 0
    rival: FakeRemote | None = None

    def push(self, dst: str, *, remote: str = "origin", hook_env: dict[str, str] | None = None, head: Sha | None = None) -> PushResult:
        self.pushes += 1
        if self.races > 0 and self.rival is not None:
            self.races -= 1
            self.rival.advance("main", {f"other-{self.pushes}.txt": "x"})
        return super().push(dst, remote=remote, hook_env=hook_env, head=head)


def test_a_lost_race_is_read_again_and_reported_as_moved_without_forcing(tmp_path: Path) -> None:
    world = _world(tmp_path)
    racing = Racing(world.wt.repo, world.wt.path)
    racing.races, racing.rival = 1, world.remote
    outcome = deliver(racing, world.work, "main", world.base)
    assert isinstance(outcome, Moved)  # the branch left the base: the caller decides, nothing more is pushed
    assert racing.pushes == 1
    assert world.remote.branches()["main"] == outcome.tip


def test_an_untouched_branch_delivers_in_one_push(tmp_path: Path) -> None:
    world = _world(tmp_path)
    assert isinstance(world.wt.repo.observe_delivery(world.work, "main", world.base), AtBase)
    assert world.wt.deliver(world.work, "main", world.base) == Delivered(DeliveryHow.PUSHED, world.work)
    assert world.remote.branches()["main"] == world.work


def test_a_remote_that_refuses_keeps_its_branch_and_is_refused(tmp_path: Path) -> None:
    world = _world(tmp_path)
    world.remote.refuses_updates = True
    assert isinstance(world.wt.deliver(world.work, "main", world.base), Refused)
    assert world.remote.branches()["main"] == world.base
