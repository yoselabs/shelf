"""Public behaviour of Allowlist against git-porcelain's in-memory repository."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from git_porcelain.testing import FakeRemote, FakeRepo, FakeWorktree

from any_allowlist import Allowed, Allowlist, Refused, Why

if TYPE_CHECKING:
    from pathlib import Path

PATH = ".factory/config.json"


def _doc(*logins: str, version: int = 1) -> str:
    return json.dumps({"version": version, "users": {"allowed": list(logins)}})


class World:
    def __init__(self, tmp_path: Path, files: dict[str, str] | None) -> None:
        self.remote = FakeRemote(str(tmp_path / "o.git"))
        self.remote.advance("main", {"README.md": "x", **(files or {})})
        self.repo = FakeRepo.clone(self.remote, tmp_path / "r")
        self.wt: FakeWorktree = self.repo.worktree(self.repo.path)

    def allowlist(self) -> Allowlist:
        return Allowlist(self.repo, "origin/main", PATH)


def test_a_listed_actor_is_allowed_and_matching_ignores_case(tmp_path: Path) -> None:
    gate = World(tmp_path, {PATH: _doc("Denis", "iorlas")}).allowlist()
    assert gate.check("denis") == Allowed("denis")
    assert gate.check("IORLAS") == Allowed("IORLAS")


def test_an_actor_not_on_a_good_list_is_refused(tmp_path: Path) -> None:
    verdict = World(tmp_path, {PATH: _doc("denis")}).allowlist().check("stranger")
    assert isinstance(verdict, Refused)
    assert verdict.why is Why.NOT_LISTED
    assert PATH in verdict.detail


def test_no_file_means_nobody(tmp_path: Path) -> None:
    verdict = World(tmp_path, None).allowlist().check("denis")
    assert isinstance(verdict, Refused)
    assert verdict.why is Why.NO_LIST


def test_a_missing_ref_means_nobody(tmp_path: Path) -> None:
    world = World(tmp_path, {PATH: _doc("denis")})
    verdict = Allowlist(world.repo, "origin/no-such-branch", PATH).check("denis")
    assert isinstance(verdict, Refused)
    assert verdict.why is Why.NO_LIST


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("not json", Why.UNREADABLE),
        ("[]", Why.UNREADABLE),
        ('{"version": 1}', Why.UNREADABLE),
        ('{"version": 1, "users": {"allowed": "denis"}}', Why.UNREADABLE),
        ('{"version": 1, "users": {"allowed": ["denis", 7]}}', Why.UNREADABLE),
        ('{"version": 1, "users": {"allowed": ["denis", ""]}}', Why.UNREADABLE),
        (_doc("denis", version=2), Why.UNSUPPORTED_VERSION),
        ('{"users": {"allowed": ["denis"]}}', Why.UNSUPPORTED_VERSION),
        (_doc(), Why.EMPTY_LIST),
    ],
)
def test_a_list_that_cannot_be_trusted_refuses_even_a_name_in_it(tmp_path: Path, text: str, why: Why) -> None:
    verdict = World(tmp_path, {PATH: text}).allowlist().check("denis")
    assert isinstance(verdict, Refused)
    assert verdict.why is why


def test_a_list_edited_on_a_branch_or_in_the_working_tree_is_ignored(tmp_path: Path) -> None:
    world = World(tmp_path, {PATH: _doc("denis")})
    world.wt.checkout_new("feature", "origin/main")
    world.wt.write_file(PATH, _doc("denis", "stranger"))
    world.wt.record("add myself", paths="all")
    world.wt.write_file(PATH, _doc("denis", "stranger", "other"))  # uncommitted too
    assert isinstance(world.allowlist().check("stranger"), Refused)
    # the same file at the branch ref does list them: only the ref the caller names decides
    assert isinstance(Allowlist(world.repo, "feature", PATH).check("stranger"), Allowed)


def test_each_check_reads_the_tip_again(tmp_path: Path) -> None:
    world = World(tmp_path, {PATH: _doc("denis")})
    gate = world.allowlist()
    assert isinstance(gate.check("newcomer"), Refused)  # at intake
    world.remote.advance("main", {PATH: _doc("denis", "newcomer")})
    world.repo.sync()
    assert gate.check("newcomer") == Allowed("newcomer")  # at start: the tip moved, the answer moved with it
    world.remote.advance("main", {PATH: _doc("denis")})
    world.repo.sync()
    assert isinstance(gate.check("newcomer"), Refused)  # removal also takes effect
