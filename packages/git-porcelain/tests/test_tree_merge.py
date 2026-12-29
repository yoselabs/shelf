from __future__ import annotations

import os
import shlex
from typing import TYPE_CHECKING

import pytest

import git_porcelain as git
from git_porcelain.testing import FakeRepo, apply_hermetic_env
from git_porcelain.testing import git as run

if TYPE_CHECKING:
    from pathlib import Path

    from git_porcelain import Repo, Worktree
    from git_porcelain.plumbing import Plumbing


@pytest.fixture(params=["real", "fake"])
def lane(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Plumbing, Repo, Worktree]:
    who = git.Identity("Author", "author@example.invalid")
    apply_hermetic_env(monkeypatch, identity=who, home=tmp_path / "home")
    path = tmp_path / "repo"
    if request.param == "fake":
        repo = FakeRepo.init(path)
        return repo.plumbing(), repo, repo.worktree(path)
    path.mkdir()
    run(path, "init", "-q", "-b", "main")
    repo = git.RealRepo(path, ambient=dict(os.environ), identity=who)
    return git, repo, repo.worktree(path)


def _record(wt: Worktree, files: dict[str, bytes | None]) -> str:
    if isinstance(wt.repo, FakeRepo):
        fake = wt.repo.worktree(wt.path)
        for path, data in files.items():
            if data is None:
                fake.remove_file(path)
            else:
                fake.write_file(path, data)
    else:
        for path, data in files.items():
            target = wt.path / path
            if data is None:
                target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
    recorded = wt.record("change")
    assert isinstance(recorded, git.Recorded)
    return str(recorded.sha)


def _fork(wt: Worktree) -> tuple[str, str, str]:
    base = _record(wt, {"clean": b"a\nb\nc\nd\ne\n", "delete": b"base\n", "binary": b"\0base\xff"})
    ours = _record(wt, {"clean": b"A\nb\nc\nd\ne\n", "delete": None, "added": b"ours\n", "binary": b"\0ours\xff"})
    wt.checkout_new("theirs", base)
    theirs = _record(
        wt,
        {"clean": b"a\nb\nc\nd\nE\n", "delete": b"edit\n", "added": b"theirs\n", "binary": b"\0theirs\xfe", "one side": b"only\n"},
    )
    wt.checkout("main")
    return base, ours, theirs


def test_consumer_sees_clean_overlaps_and_conflicts_then_builds_a_commit_without_checkout_changes(
    lane: tuple[Plumbing, Repo, Worktree],
) -> None:
    api, repo, wt = lane
    base, ours, theirs = _fork(wt)
    before = wt.snapshot("HEAD")
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    assert (merged.base, merged.ours, merged.theirs) == (base, ours, theirs)
    assert set(merged.paths) == {"clean", "delete", "added", "binary"}
    assert merged.paths["clean"] == git.MergePath(b"a\nb\nc\nd\ne\n", b"A\nb\nc\nd\ne\n", b"a\nb\nc\nd\nE\n", conflicted=False)
    assert merged.paths["delete"] == git.MergePath(b"base\n", None, b"edit\n", conflicted=True)
    assert merged.paths["added"] == git.MergePath(None, b"ours\n", b"theirs\n", conflicted=True)
    assert merged.paths["binary"].ours == b"\0ours\xff"
    assert merged.paths["binary"].conflicted
    who = git.Identity("Consumer", "consumer@example.invalid")
    with pytest.raises(git.UnmergedPaths):
        api.commit_merge(wt.path, merged, {}, author=who, committer=who, message="merge", ambient=dict(os.environ))
    sha = api.commit_merge(
        wt.path,
        merged,
        {"delete": None, "added": b"chosen\xff", "binary": b"\0chosen\xfe", "clean": b"consumer\n"},
        author=who,
        committer=who,
        message="merge",
        trailers=[("App-Entity", "note/a")],
        ambient=dict(os.environ),
        config={"commit.gpgSign": "true"},
    )
    tree = repo.tree(sha)
    assert tree is not None
    assert tree.read("delete") is None
    assert tree.read("clean") == b"consumer\n"
    assert tree.read("added") == b"chosen\xff"
    assert tree.read("binary") == b"\0chosen\xfe"
    assert tree.read("one side") == b"only\n"
    assert repo.commit("HEAD") == ours
    assert wt.snapshot("HEAD") == before
    if not isinstance(repo, FakeRepo):
        assert run(wt.path, "show", "-s", "--format=%P", sha).strip() == f"{ours} {theirs}"
        assert run(wt.path, "show", "-s", "--format=%an%n%cn%n%(trailers:only)", sha).splitlines()[:3] == [
            "Consumer",
            "Consumer",
            "App-Entity: note/a",
        ]
        hooks = wt.path / ".git" / "hooks"
        hooks.mkdir(exist_ok=True)
        hook = hooks / "post-merge"
        hook.write_text('#!/bin/sh\n: > "$GIT_DIR/hook-ran"\n', encoding="utf-8")
        hook.chmod(0o755)
        run(wt.path, "config", "core.hooksPath", str(hooks))
    api.advance_merge(wt.path, merged, sha, ambient=dict(os.environ))
    assert repo.commit("HEAD") == sha
    if not isinstance(repo, FakeRepo):
        assert not (wt.path / ".git" / "hook-ran").exists()


def test_clean_git_merge_can_be_kept_without_a_resolution(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, repo, wt = lane
    base = _record(wt, {"file": b"a\nb\nc\nd\ne\n"})
    ours = _record(wt, {"file": b"A\nb\nc\nd\ne\n"})
    wt.checkout_new("theirs", base)
    theirs = _record(wt, {"file": b"a\nb\nc\nd\nE\n"})
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    who = git.Identity("T", "t@example.invalid")
    sha = api.commit_merge(wt.path, merged, {}, author=who, committer=who, message="merge", ambient=dict(os.environ))
    tree = repo.tree(sha)
    assert tree is not None
    assert tree.read("file") == b"A\nb\nc\nd\nE\n"


def test_advancing_refuses_stale_head_and_overwriting_local_edits(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, repo, wt = lane
    base = _record(wt, {"file": b"base\n"})
    theirs = _record(wt, {"file": b"next\n"})
    wt.checkout_new("ours", base)
    merged = api.merge_tree(wt.path, base, theirs, ambient=dict(os.environ))
    who = git.Identity("T", "t@example.invalid")
    sha = api.commit_merge(wt.path, merged, {}, author=who, committer=who, message="merge", ambient=dict(os.environ))
    if isinstance(repo, FakeRepo):
        repo.worktree(wt.path).write_file("file", b"local\n")
    else:
        (wt.path / "file").write_bytes(b"local\n")
    with pytest.raises(git.DirtyTree):
        api.advance_merge(wt.path, merged, sha, ambient=dict(os.environ))
    assert repo.commit("HEAD") == base
    wt.reset(base, mode="hard")
    wt.checkout("main")
    with pytest.raises(git.RefRace):
        api.advance_merge(wt.path, merged, sha, ambient=dict(os.environ))
    assert repo.commit("HEAD") == theirs


def test_unrelated_histories_are_refused(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, repo, wt = lane
    ours = _record(wt, {"file": b"ours\n"})
    tree = repo.tree(ours)
    assert tree is not None
    theirs = repo.commit_tree(str(tree.sha), [], "unrelated")
    with pytest.raises(git.GitError, match="unrelated"):
        api.merge_tree(wt.path, ours, str(theirs), ambient=dict(os.environ))


def test_identical_changes_and_deletions_are_still_exposed(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, _, wt = lane
    base = _record(wt, {"same": b"base\n", "gone": b"base\n"})
    ours = _record(wt, {"same": b"same\n", "gone": None, "new": b"added\n"})
    wt.checkout_new("theirs", base)
    theirs = _record(wt, {"same": b"same\n", "gone": None, "new": b"added\n", "side": b"side\n"})
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    assert merged.paths == {
        "same": git.MergePath(b"base\n", b"same\n", b"same\n", conflicted=False),
        "gone": git.MergePath(b"base\n", None, None, conflicted=False),
        "new": git.MergePath(None, b"added\n", b"added\n", conflicted=False),
    }


def test_renames_are_independent_paths(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, _, wt = lane
    base = _record(wt, {"old": b"base\n"})
    ours = _record(wt, {"old": None, "new": b"base\n"})
    wt.checkout_new("theirs", base)
    theirs = _record(wt, {"old": b"edit\n"})
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    assert merged.paths == {"old": git.MergePath(b"base\n", None, b"edit\n", conflicted=True)}


def test_real_index_and_dirty_files_survive_even_with_an_index_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    who = git.Identity("T", "t@example.invalid")
    apply_hermetic_env(monkeypatch, identity=who, home=tmp_path / "home")
    run(tmp_path, "init", "-q", "-b", "main")
    wt = git.RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path)
    _, ours, theirs = _fork(wt)
    (tmp_path / "staged").write_bytes(b"staged\n")
    run(tmp_path, "add", "staged")
    (tmp_path / "staged").write_bytes(b"unstaged\n")
    index = tmp_path / ".git" / "index"
    before = index.read_bytes()
    lock = index.with_name("index.lock")
    lock.write_bytes(b"held")
    hooks = tmp_path / ".git" / "hooks"
    hooks.mkdir(exist_ok=True)
    for name in ("post-index-change", "post-merge", "reference-transaction"):
        hook = hooks / name
        hook.write_text('#!/bin/sh\n: > "$GIT_DIR/hook-ran"\n', encoding="utf-8")
        hook.chmod(0o755)
    run(tmp_path, "config", "core.hooksPath", str(hooks))
    merged = git.merge_tree(tmp_path, ours, theirs, ambient=dict(os.environ))
    git.commit_merge(
        tmp_path,
        merged,
        {p: e.ours for p, e in merged.paths.items()},
        author=who,
        committer=who,
        message="merge",
        ambient=dict(os.environ),
        config={"core.hooksPath": str(hooks)},
    )
    assert index.read_bytes() == before
    assert lock.read_bytes() == b"held"
    assert (tmp_path / "staged").read_bytes() == b"unstaged\n"
    assert not (tmp_path / ".git" / "hook-ran").exists()
    assert run(tmp_path, "rev-parse", "HEAD").strip() == ours


@pytest.mark.parametrize("version", [b"git version 2.37.9\n", b"unrecognized Git\n"])
def test_old_or_unknown_git_versions_fail_loudly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: bytes) -> None:
    apply_hermetic_env(monkeypatch, identity=None, home=tmp_path / "home")

    executable = tmp_path / "git"
    executable.write_text(
        f'#!/bin/sh\ncase " $* " in\n*" --version "*) printf \'%s\' {shlex.quote(version.decode())};;\n*) exit 99;;\nesac\n'
    )
    executable.chmod(0o755)
    with pytest.raises(git.GitUnavailable, match=r"requires Git >= 2\.38"):
        git.merge_tree(tmp_path, "ours", "theirs", ambient={**os.environ, "PATH": str(tmp_path)})


def test_fast_forward_cannot_be_replaced_by_a_divergent_commit(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, repo, wt = lane
    _, ours, theirs = _fork(wt)
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    with pytest.raises(git.NotFastForward):
        api.advance_merge(wt.path, merged, theirs, ambient=dict(os.environ))
    assert repo.commit("HEAD") == ours


def test_literal_path_names_and_lfs_pointers_are_blobs(lane: tuple[Plumbing, Repo, Worktree]) -> None:
    api, repo, wt = lane
    path = "-literal\tname\n.md"
    pointer = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 123\n"
    base = _record(wt, {path: b"base\n"})
    ours = _record(wt, {path: pointer})
    wt.checkout_new("theirs", base)
    theirs = _record(wt, {path: b"other\n"})
    merged = api.merge_tree(wt.path, ours, theirs, ambient=dict(os.environ))
    assert merged.paths[path] == git.MergePath(b"base\n", pointer, b"other\n", conflicted=True)
    who = git.Identity("T", "t@example.invalid")
    sha = api.commit_merge(wt.path, merged, {path: pointer}, author=who, committer=who, message="merge", ambient=dict(os.environ))
    tree = repo.tree(sha)
    assert tree is not None
    assert tree.read(path) == pointer
