"""A hook's bound index supplies both its changed paths and its staged tree, across directory changes."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import stream_proc
from contract_support import needs_raw_names
from stream_proc import Captured

from git_porcelain import GitUnavailable, RealRepo
from git_porcelain.testing import apply_hermetic_env, git

if TYPE_CHECKING:
    from collections.abc import Mapping


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RealRepo:
    apply_hermetic_env(monkeypatch)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    (root / "file").write_bytes(b"base")
    git(root, "add", "file")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
    return RealRepo(root, ambient=dict(os.environ))


@pytest.mark.parametrize("index_path", [".git/alternate", "../outside-index"])
def test_alternate_index_binds_diff_and_tree_before_chdir(repo: RealRepo, monkeypatch: pytest.MonkeyPatch, index_path: str) -> None:
    root = repo.path
    monkeypatch.chdir(root)
    env = {"GIT_INDEX_FILE": index_path}
    repo.run(root, "read-tree", "HEAD", env=env)
    (root / "file").write_bytes(b"staged\x00\xff")
    (root / "odd\n[name]").write_bytes(b"new")
    repo.run(root, "add", "--", "file", "odd\n[name]", env=env)
    (root / "file").write_bytes(b"unstaged")
    default_before = (root / ".git/index").read_bytes()
    index = repo.index_from_env(env)
    env["GIT_INDEX_FILE"] = "wrong-index"
    before = index.changed_paths(), index.tree()
    assert before[1] == repo.run(root, "write-tree", env={"GIT_INDEX_FILE": index_path}).out.strip()
    monkeypatch.chdir(root.parent)
    assert (index.changed_paths(), index.tree()) == before
    assert before[0] == ("file", "odd\n[name]")
    assert index.changed_paths(include=["odd\n[name]"]) == ("odd\n[name]",)
    assert index.changed_paths("HEAD", include=["absent"]) == ()
    tree = repo.tree(before[1])
    assert tree is not None
    assert tree.read("file") == b"staged\x00\xff"
    assert tree.read("odd\n[name]") == b"new"
    assert (root / ".git/index").read_bytes() == default_before
    assert repo.index_from_env({}).changed_paths() == ()


@pytest.mark.parametrize("absolute", [False, True])
def test_index_path_trailing_slash_keeps_gits_error(repo: RealRepo, monkeypatch: pytest.MonkeyPatch, absolute: bool) -> None:
    monkeypatch.chdir(repo.path)
    path = str(repo.path / ".git/index") if absolute else ".git/index"
    env = {"GIT_INDEX_FILE": path + "/"}
    for args in [("diff", "--cached", "--name-only"), ("write-tree",)]:
        done = repo.try_run(repo.path, *args, env=env)
        assert done.rc != 0
        assert "Not a directory" in done.err
    index = repo.index_from_env(env)
    monkeypatch.chdir(repo.path.parent)
    with pytest.raises(GitUnavailable, match="Not a directory"):
        index.changed_paths()
    with pytest.raises(GitUnavailable, match="Not a directory"):
        index.tree()


@needs_raw_names
def test_changed_paths_preserves_distinct_non_utf8_names(repo: RealRepo) -> None:
    names = (b"name\xfe", b"name\xff")
    for name in names:
        (repo.path / os.fsdecode(name)).write_bytes(b"staged")
    repo.run(repo.path, "add", "--", *(os.fsdecode(name) for name in names))
    expected = repo.run(repo.path, "diff", "--cached", "--name-only", "-z").raw.split(b"\0")[:-1]
    assert expected == list(names)
    paths = repo.index_from_env({}).changed_paths()
    assert tuple(os.fsencode(path) for path in paths) == names
    assert len(set(paths)) == 2


def test_relative_checkout_keeps_pin_for_bound_index(repo: RealRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(repo.path)
    pinned = RealRepo(Path(), pins={Path(): Path(".git")}, ambient=dict(os.environ))
    expected = pinned.run(Path(), "write-tree").out.strip()
    index = pinned.index_from_env({})
    monkeypatch.chdir(repo.path.parent)
    assert index.changed_paths() == ()
    assert index.tree() == expected


@needs_raw_names
def test_non_utf8_default_index_path_reaches_both_operations(repo: RealRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    gitdir = repo.path / os.fsdecode(b"meta\xff")
    (repo.path / ".git").rename(gitdir)
    pinned = RealRepo(repo.path, pins={repo.path: gitdir}, ambient=dict(os.environ))
    (repo.path / "file").write_bytes(b"staged")
    pinned.run(repo.path, "add", "file")
    expected_tree = pinned.run(repo.path, "write-tree").out.strip()
    index = pinned.index_from_env({})
    used_paths: list[bytes] = []
    capture = stream_proc.capture

    def record_index(argv: list[str], *, env: Mapping[str, str], timeout: float, **kwargs: bytes | None) -> Captured:
        used_paths.append(os.fsencode(env["GIT_INDEX_FILE"]))
        return capture(argv, env=env, timeout=timeout, input=kwargs["input"])

    monkeypatch.setattr(stream_proc, "capture", record_index)
    paths = index.changed_paths()
    tree = index.tree()
    assert used_paths == [os.fsencode(gitdir / "index")] * 2
    assert paths == ("file",)
    assert tree == expected_tree


def test_unmerged_index_tree_reports_gits_error(repo: RealRepo) -> None:
    blob = repo.run(repo.path, "rev-parse", "HEAD:file").out.strip()
    repo.run(repo.path, "update-index", "--index-info", stdin=f"0 {'0' * 40}\tfile\n100644 {blob} 1\tfile\n100644 {blob} 2\tfile\n")
    done = repo.try_run(repo.path, "write-tree")
    assert done.rc != 0
    assert "unmerged" in done.err
    with pytest.raises(GitUnavailable, match="unmerged"):
        repo.index_from_env({}).tree()


def test_default_index_keeps_staged_contents_and_is_live(repo: RealRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    index = repo.index_from_env({})
    assert index.changed_paths() == ()
    first = index.tree()
    (repo.path / "file").write_bytes(b"staged")
    git(repo.path, "add", "file")
    (repo.path / "file").write_bytes(b"unstaged")
    monkeypatch.chdir(repo.path.parent)
    assert index.changed_paths() == ("file",)
    second = index.tree()
    assert second != first
    tree = repo.tree(second)
    assert tree is not None
    assert tree.read("file") == b"staged"
    assert repo.run(repo.path, "write-tree").out.strip() == second


def test_unborn_default_index_and_bad_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    git(tmp_path, "init", "-q")
    (tmp_path / "first").write_text("first")
    git(tmp_path, "add", "first")
    repo = RealRepo(tmp_path, ambient=dict(os.environ))
    index = repo.index_from_env({})
    assert index.changed_paths() == ("first",)
    assert repo.tree(index.tree()) is not None
    with pytest.raises(ValueError, match="revision"):
        index.changed_paths("--output=bad")
    with pytest.raises(GitUnavailable):
        index.changed_paths("missing")


def test_git_runs_pre_commit_at_root_with_the_relative_alternate_index(repo: RealRepo) -> None:
    root = repo.path
    sub = root / "sub"
    sub.mkdir()
    hooks = root / ".git/hooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-commit"
    hook.write_text('#!/bin/sh\npwd > hook-cwd\nprintf "%s" "$GIT_INDEX_FILE" > hook-index\ngit write-tree > hook-tree\nexit 1\n')
    hook.chmod(0o755)
    env = {**os.environ, "GIT_INDEX_FILE": ".git/alternate"}
    repo.run(root, "read-tree", "HEAD", env={"GIT_INDEX_FILE": ".git/alternate"})
    (root / "file").write_bytes(b"alternate")
    repo.run(root, "add", "file", env={"GIT_INDEX_FILE": ".git/alternate"})
    done = subprocess.run(
        [
            "git",
            "-C",
            str(sub),
            "-c",
            f"core.hooksPath={hooks}",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "commit",
            "-m",
            "probe",
        ],
        env=env,
        capture_output=True,
        check=False,
    )
    assert done.returncode == 1
    assert (root / "hook-cwd").read_text().strip() == str(root)
    # Replay the exact environment and working directory observed by the real hook.
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(root)
        index = repo.index_from_env({"GIT_INDEX_FILE": (root / "hook-index").read_text()})
        patch.chdir(sub)
        assert index.changed_paths() == ("file",)
        assert index.tree() == (root / "hook-tree").read_text().strip()
