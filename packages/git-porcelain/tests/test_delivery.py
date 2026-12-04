"""The delivery rule where one contract scenario cannot reach: a race between the read and the push, and a refusing remote."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, override

from git_porcelain import AtBase, Delivered, DeliveryHow, Gone, HookRefused, Moved, NoTarget, Refused, Sha, Unreachable
from git_porcelain.delivery import deliver
from git_porcelain.testing import FakeRemote, FakeRepo, FakeWorktree

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from git_porcelain.api import PushResult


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

    @override
    def push(self, dst: str, *, remote: str = "origin", hook_env: Mapping[str, str] | None = None, head: Sha | None = None) -> PushResult:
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
    assert world.wt.deliver(world.work, "main", world.base) == Delivered(DeliveryHow.PUSHED, Sha(world.work))
    assert world.remote.branches()["main"] == world.work


def test_a_remote_that_refuses_keeps_its_branch_and_is_refused(tmp_path: Path) -> None:
    world = _world(tmp_path)
    world.remote.refuses_updates = True
    assert isinstance(world.wt.deliver(world.work, "main", world.base), Refused)
    assert world.remote.branches()["main"] == world.base


def test_a_remote_rejected_push_while_the_branch_moved_is_the_race_not_a_policy_refusal(tmp_path: Path) -> None:
    world = _world(tmp_path)
    racing = Racing(world.wt.repo, world.wt.path)
    racing.races, racing.rival = 1, world.remote
    world.remote.refuses_updates = True  # the rival's push moved the branch, then the receive hook answered the lost update
    outcome = deliver(racing, world.work, "main", world.base)
    assert isinstance(outcome, Moved)
    assert outcome.tip == world.remote.branches()["main"]


def test_a_branch_that_keeps_changing_ends_the_rounds_with_the_branch_as_found(tmp_path: Path) -> None:
    world = _world(tmp_path)
    racing = Racing(world.wt.repo, world.wt.path)
    racing.races, racing.rival = 9, world.remote
    outcome = deliver(racing, world.work, "main", world.base)
    assert isinstance(outcome, Moved)
    assert racing.pushes == 1  # the first lost race already moved the branch off the base: nothing is pushed over it


def test_a_transport_failure_and_a_hook_are_told_apart_from_a_refusal(tmp_path: Path) -> None:
    world = _world(tmp_path)
    world.wt.repo.hooks.push_transport_failure = "reset by peer"
    assert isinstance(world.wt.deliver(world.work, "main", world.base), Unreachable)
    world.wt.repo.hooks.push_transport_failure = None
    world.wt.repo.hooks.refuse_push = True
    assert isinstance(world.wt.deliver(world.work, "main", world.base), HookRefused)
    assert world.remote.branches()["main"] == world.base  # nothing was pushed either time


def test_a_commit_the_repository_never_had_is_delivered_when_the_remote_holds_it_and_gone_otherwise(tmp_path: Path) -> None:
    world = _world(tmp_path)
    theirs = world.remote.advance("main", {"g.txt": "g"})  # a commit this repository has not fetched
    assert world.wt.repo.observe_delivery(theirs, "main", world.base) == Delivered(DeliveryHow.ALREADY, Sha(theirs))
    assert isinstance(world.wt.repo.observe_delivery("2" * 40, "main", theirs), AtBase)
    assert isinstance(world.wt.deliver("2" * 40, "main", theirs), Gone)
    assert isinstance(world.wt.deliver(world.work, "gone", world.base), NoTarget)
