"""Revision file reads inspect immutable entry modes before reading bytes."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from git_porcelain import Identity, MissingRevision, NotRegularFile, RealRepo, Repo, unsafe_repo_path
from git_porcelain.testing import FakeRepo, apply_hermetic_env


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RealRepo:
    apply_hermetic_env(monkeypatch, identity=Identity("Reader", "reader@example.invalid"), home=tmp_path / "home")
    root = tmp_path / "objects.git"
    root.mkdir()
    repository = RealRepo(root, ambient=dict(os.environ))
    repository.run(root, "init", "--bare", "-q")
    blob = repository.run(root, "hash-object", "-w", "--stdin", stdin="exact\x00\udcff\r\n").out.strip()
    link = repository.run(root, "hash-object", "-w", "--stdin", stdin="directory").out.strip()
    subtree = repository.run(root, "mktree", stdin=f"100644 blob {blob}\tfile\n120000 blob {link}\tlink\n").out.strip()
    parent = repository.commit_tree(subtree, [], "submodule target")
    entries = (
        f"100644 blob {blob}\tplain\n"
        f"100755 blob {blob}\texecutable\n"
        f"120000 blob {link}\tlink\n"
        f"160000 commit {parent}\tgitlink\n"
        f"040000 tree {subtree}\tdirectory\n"
        f"100644 blob {blob}\t[odd]*\tname\n"
        f"100644 blob {blob}\tname\udcff\n"
        f"120000 blob {link}\tlink\udcff\n"
        f"040000 tree {subtree}\tdirectory\udcff\n"
    )
    tree = repository.run(root, "mktree", stdin=entries).out.strip()
    commit = repository.commit_tree(tree, [], "snapshot")
    repository.run(root, "tag", "-a", "snapshot", "-m", "annotated", commit)
    return repository


@pytest.mark.parametrize(
    "path", ["plain", "executable", "directory/file", "[odd]*\tname", os.fsdecode(b"name\xff"), os.fsdecode(b"directory\xff/file")]
)
def test_read_regular_keeps_exact_bytes_from_an_annotated_tag(repo: RealRepo, path: str) -> None:
    assert repo.read_regular("snapshot", path) == b"exact\x00\xff\r\n"


@pytest.mark.parametrize(
    ("path", "mode"),
    [
        ("link", "120000"),
        ("gitlink", "160000"),
        ("directory", "040000"),
        ("link/file", "120000"),
        (os.fsdecode(b"link\xff"), "120000"),
        (os.fsdecode(b"link\xff/file"), "120000"),
        (os.fsdecode(b"directory\xff"), "040000"),
        (os.fsdecode(b"directory\xff/link"), "120000"),
        (os.fsdecode(b"directory\xff/link/file"), "120000"),
    ],
)
def test_read_regular_refuses_nonregular_entries(repo: RealRepo, path: str, mode: str) -> None:
    with pytest.raises(NotRegularFile) as caught:
        repo.read_regular("snapshot", path)
    error = caught.value
    assert (error.path, error.revision, error.commit, error.mode) == (path, "snapshot", repo.commit("snapshot"), mode)
    assert all(value in str(error) for value in (repr(path), "snapshot", error.commit, mode))


@pytest.mark.parametrize("path", ["absent", "directory/absent"])
def test_read_regular_preserves_missing_path_result(repo: RealRepo, path: str) -> None:
    assert repo.read_regular("snapshot", path) is None


@pytest.mark.parametrize("path", ["", "../plain", ".git/config", "directory//file", "plain\n", "/plain"])
def test_read_regular_validates_repository_paths(repo: RealRepo, path: str) -> None:
    with pytest.raises(ValueError):
        repo.read_regular("snapshot", path)


@pytest.mark.parametrize("implementation", ["real", "fake"])
def test_read_regular_common_contract(repo: RealRepo, tmp_path: Path, implementation: str) -> None:
    reader: Repo = repo
    if implementation == "fake":
        fake = FakeRepo.init(tmp_path / "fake")
        wt = fake.worktree(fake.path)
        wt.write_file("plain", "exact\n")
        wt.write_file("directory/file", "nested\n")
        wt.record("snapshot", paths="all")
        reader = fake
        revision = "HEAD"
    else:
        revision = "snapshot"
    sha = reader.commit(revision)
    assert reader.read_regular(str(sha), "plain") is not None
    assert reader.read_regular(revision, "absent") is None
    with pytest.raises(NotRegularFile) as caught:
        reader.read_regular(revision, "directory")
    assert (caught.value.mode, caught.value.commit) == ("040000", sha)
    with pytest.raises(NotRegularFile, match="100644"):
        reader.read_regular(revision, "plain/file")
    with pytest.raises(ValueError):
        reader.read_regular(revision, "../plain")
    with pytest.raises(MissingRevision):
        reader.read_regular("unknown-revision", "plain")
    with pytest.raises(ValueError):
        reader.read_regular("--all", "plain")


@pytest.mark.parametrize("implementation", ["real", "fake"])
@pytest.mark.parametrize("kind", ["tree", "blob"])
@pytest.mark.parametrize("revision", ["t", "t^", "t~1", "t^{commit}", "missing-ref"])
def test_read_regular_refuses_noncommit_revisions(repo: RealRepo, tmp_path: Path, implementation: str, kind: str, revision: str) -> None:
    reader: Repo = repo
    if implementation == "fake":
        fake = FakeRepo.init(tmp_path / "fake")
        wt = fake.worktree(fake.path)
        wt.write_file("plain", "content")
        wt.record("snapshot", paths="all")
        tree = fake.tree("HEAD")
        assert tree is not None
        target = wt.snapshot("HEAD").tree if kind == "tree" else tree.files["plain"][1]
        reader = fake
    else:
        expression = "snapshot^{tree}" if kind == "tree" else "snapshot:plain"
        target = repo.run(repo.path, "rev-parse", expression).out.strip()
    reader.tag("t", target)
    with pytest.raises(MissingRevision) as caught:
        reader.read_regular(revision, "plain")
    assert caught.type is MissingRevision


@given(path=st.one_of(st.text(), st.sampled_from(["file", "folder", "folder/file", "file/child"])), data=st.binary())
@settings(derandomize=True, max_examples=80)
def test_read_regular_arbitrary_paths_preserve_bytes_or_raise_documented_errors(path: str, data: bytes) -> None:
    repo = FakeRepo.init(Path("/virtual"))
    wt = repo.worktree(repo.path)
    wt.write_file("file", data)
    wt.write_file("folder/file", data)
    wt.record("snapshot", paths="all")
    if unsafe_repo_path(path):
        with pytest.raises(ValueError):
            repo.read_regular("HEAD", path)
    elif path == "folder" or path.startswith(("file/", "folder/file/")):
        with pytest.raises(NotRegularFile):
            repo.read_regular("HEAD", path)
    else:
        assert repo.read_regular("HEAD", path) == (data if path in {"file", "folder/file"} else None)
