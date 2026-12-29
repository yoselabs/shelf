from __future__ import annotations

import os
import shlex
from typing import TYPE_CHECKING

import pytest

import git_porcelain as git
from git_porcelain.testing import FakeRemote, FakeRepo, apply_hermetic_env
from git_porcelain.testing import git as run

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(params=["real", "fake"])
def clones(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[git.RealRepo | FakeRepo, git.RealRepo | FakeRepo]:
    apply_hermetic_env(monkeypatch, identity=git.Identity("runner", "runner@example.invalid"), home=tmp_path)
    if request.param == "fake":
        remote = FakeRemote(str(tmp_path / "remote.git"))
        return FakeRepo.clone(remote, tmp_path / "one"), FakeRepo.clone(remote, tmp_path / "two")
    remote_path = tmp_path / "remote.git"
    run(tmp_path, "init", "--bare", "-b", "main", str(remote_path))
    repos = []
    for name in ("one", "two"):
        path = tmp_path / name
        run(tmp_path, "clone", str(remote_path), str(path))
        repos.append(git.RealRepo(path, ambient=dict(os.environ)))
    return repos[0], repos[1]


def test_claim_takeover_and_release_compare_explicit_values(clones: tuple[git.RealRepo | FakeRepo, git.RealRepo | FakeRepo]) -> None:
    one, two = clones
    first = one.empty_commit("first owner")
    second = two.empty_commit("second owner")
    ref = "refs/claims/job"
    a, b = one.worktree(one.path), two.worktree(two.path)
    assert a.push_refs("origin", [git.RefLease(ref, first, None)]) == (git.RefTaken(ref),)
    assert isinstance(b.push_refs("origin", [git.RefLease(ref, second, None)])[0], git.RefRefused)
    assert b.push_refs("origin", [git.RefLease(ref, second, first)]) == (git.RefTaken(ref),)
    assert isinstance(a.push_refs("origin", [git.RefLease(ref, None, first)])[0], git.RefRefused)
    assert b.push_refs("origin", [git.RefLease(ref, None, second)]) == (git.RefTaken(ref),)
    assert a.push_refs("origin", [git.RefLease(ref, first, None)]) == (git.RefTaken(ref),)


@pytest.mark.parametrize("operation", ["push_refs", "push_refs_partial"])
def test_batch_race_has_atomic_or_per_ref_outcomes(
    clones: tuple[git.RealRepo | FakeRepo, git.RealRepo | FakeRepo],
    operation: str,
) -> None:
    one, two = clones
    first, second = one.empty_commit("one"), two.empty_commit("two")
    occupied, free = "refs/claims/occupied", "refs/claims/free"
    assert one.worktree(one.path).push_refs("origin", [git.RefLease(occupied, first, None)]) == (git.RefTaken(occupied),)
    worktree = two.worktree(two.path)
    push = worktree.push_refs if operation == "push_refs" else worktree.push_refs_partial
    result = push("origin", [git.RefLease(occupied, second, None), git.RefLease(free, second, None)])
    assert isinstance(result[0], git.RefRefused)
    assert result[0].reason
    refs = {r.name: r.oid for r in one.ls_remote("origin")}
    assert refs[occupied] == first
    if operation == "push_refs":
        assert isinstance(result[1], git.RefRefused)
        assert free not in refs
    else:
        assert result[1] == git.RefTaken(free)
        assert refs[free] == second


def test_publish_and_claim_deletion_stay_atomic_and_branch_requires_fast_forward(
    clones: tuple[git.RealRepo | FakeRepo, git.RealRepo | FakeRepo],
) -> None:
    one, two = clones
    first, second = one.empty_commit("one"), two.empty_commit("two")
    claim, branch = "refs/claims/job", "refs/heads/main"
    a, b = one.worktree(one.path), two.worktree(two.path)
    assert a.push_refs("origin", [git.RefPush(branch, first), git.RefLease(claim, first, None)]) == (
        git.RefTaken(branch),
        git.RefTaken(claim),
    )
    refused = b.push_refs("origin", [git.RefPush(branch, second), git.RefLease(claim, None, first)])
    assert all(isinstance(item, git.RefRefused) for item in refused)
    assert {r.name: r.oid for r in one.ls_remote("origin")}[claim] == first
    tree = one.tree(first)
    assert tree is not None
    child = one.commit_tree(tree.sha, [first], "published")
    stale = a.push_refs("origin", [git.RefPush(branch, child), git.RefLease(claim, None, second)])
    assert all(isinstance(item, git.RefRefused) for item in stale)
    assert {r.name: r.oid for r in one.ls_remote("origin")}[branch] == first
    assert a.push_refs("origin", [git.RefPush(branch, child), git.RefLease(claim, None, first)]) == (
        git.RefTaken(branch),
        git.RefTaken(claim),
    )
    refs = {r.name: r.oid for r in one.ls_remote("origin")}
    assert refs[branch] == child
    assert claim not in refs


def test_path_surface_creates_parentless_empty_commit_and_skips_hooks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, identity=git.Identity("runner", "runner@example.invalid"), home=tmp_path, config={})
    repo, remote = tmp_path / "repo", tmp_path / "remote.git"
    run(tmp_path, "init", "--bare", str(remote))
    run(tmp_path, "init", str(repo))
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    marker = tmp_path / "hook-ran"
    hook = hooks / "pre-push"
    hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n")
    hook.chmod(0o755)
    ambient = dict(os.environ)
    identity = git.Identity("runner", "runner@example.invalid")
    sha = git.empty_commit(repo, "claim message", ambient=ambient, author=identity, committer=identity)
    assert run(repo, "show", "-s", "--format=%P", sha).strip() == ""
    assert run(repo, "ls-tree", sha).strip() == ""
    assert run(repo, "show", "-s", "--format=%B", sha).strip() == "claim message"
    ref = "refs/claims/job"
    assert git.push_refs(
        repo,
        str(remote),
        [git.RefLease(ref, sha, None)],
        ambient=ambient,
        config={"core.hooksPath": str(hooks)},
        timeout=10,
    ) == (git.RefTaken(ref),)
    assert not marker.exists()
    with pytest.raises(git.RemoteError):
        git.push_refs_partial(repo, str(tmp_path / "missing.git"), [git.RefLease(ref, sha, None)], ambient=ambient)


@pytest.mark.parametrize("operation", ["push_refs", "push_refs_partial"])
@pytest.mark.parametrize(("message", "reason"), [("Permission denied (publickey)", "auth"), ("Could not resolve host", "offline")])
def test_transport_errors_raise_remote_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    operation: str,
    message: str,
    reason: str,
) -> None:
    apply_hermetic_env(monkeypatch, identity=None, home=tmp_path / "home")
    executable = tmp_path / "git"
    executable.write_text(f"#!/bin/sh\nprintf '%s' {shlex.quote(message)} >&2\nexit 128\n")
    executable.chmod(0o755)
    push = git.push_refs if operation == "push_refs" else git.push_refs_partial
    with pytest.raises(git.RemoteError) as caught:
        push(tmp_path, "origin", [git.RefLease("refs/claims/job", "a" * 40, None)], ambient={"PATH": str(tmp_path)})
    assert caught.value.reason == reason


def test_identical_tip_is_a_git_noop_not_ownership_evidence(
    clones: tuple[git.RealRepo | FakeRepo, git.RealRepo | FakeRepo],
) -> None:
    one, _ = clones
    sha = one.empty_commit("owner")
    claim = git.RefLease("refs/claims/job", sha, None)
    wt = one.worktree(one.path)
    assert wt.push_refs("origin", [claim]) == (git.RefTaken(claim.ref),)
    assert wt.push_refs("origin", [claim]) == (git.RefTaken(claim.ref),)
