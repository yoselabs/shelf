from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import stream_proc
from hypothesis import given, settings
from hypothesis import strategies as st

from git_porcelain import GitUnavailable, Identity, MissingRevision, NotRegularFile, RealRepo, Repo, unsafe_repo_path
from git_porcelain.testing import FakeRepo, apply_hermetic_env

from .contract_support import needs_raw_names

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from git_porcelain.real_done import Done


@pytest.mark.parametrize("listing", [b"? file", b"? file\0? file\0", b"? fi\0? \0? le\0"], ids=["truncated", "duplicate", "nul"])
def test_dirty_refuses_malformed_ignored_listings(tmp_path: Path, git_process: Callable[..., None], listing: bytes) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing if "ls-files" in argv else b"", b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path).dirty(ignored_under=["file"])


def test_dirty_preserves_literal_ignored_names(tmp_path: Path, git_process: Callable[..., None]) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = b"? folder/raw\xff\0? folder/raw\xfe\0" if "ls-files" in argv else b""
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    state = RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path).dirty(ignored_under=["folder"])
    assert state.ignored == ("folder/raw\udcfe", "folder/raw\udcff")


def _read_repository(tmp_path: Path) -> RealRepo:
    root = tmp_path / "objects.git"
    root.mkdir()
    repository = RealRepo(root, ambient=dict(os.environ))
    repository.run(root, "init", "--bare", "-q")
    blob = repository.run(root, "hash-object", "-w", "--stdin", stdin="exact\x00\udcff\r\n").out.strip()
    empty = repository.run(root, "hash-object", "-w", "--stdin", stdin="").out.strip()
    link = repository.run(root, "hash-object", "-w", "--stdin", stdin="directory").out.strip()
    files = "".join(f"100644 blob {blob if i % 2 else empty}\tfile-{i}\n" for i in range(100))
    subtree = repository.run(root, "mktree", stdin=f"100644 blob {blob}\tfile\n120000 blob {link}\tlink\n{files}").out.strip()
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


@pytest.fixture(scope="session")
def read_seed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("read-seed")
    with pytest.MonkeyPatch.context() as patch:
        apply_hermetic_env(patch, identity=Identity("Reader", "reader@example.invalid"), home=root / "home")
        return _read_repository(root).path


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read_seed: Path) -> RealRepo:
    apply_hermetic_env(monkeypatch, identity=Identity("Reader", "reader@example.invalid"), home=tmp_path / "home")
    root = shutil.copytree(read_seed, tmp_path / "objects.git")
    return RealRepo(root, ambient=dict(os.environ))


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("plain", b"exact\x00\xff\r\n"),
        ("executable", b"exact\x00\xff\r\n"),
        ("directory/file", b"exact\x00\xff\r\n"),
        ("[odd]*\tname", b"exact\x00\xff\r\n"),
        (os.fsdecode(b"name\xff"), b"exact\x00\xff\r\n"),
        (os.fsdecode(b"directory\xff/file"), b"exact\x00\xff\r\n"),
        ("directory/file-0", b""),
        ("directory/file-1", b"exact\x00\xff\r\n"),
    ],
)
def test_read_regular_keeps_exact_bytes_from_an_annotated_tag(repo: RealRepo, path: str, expected: bytes) -> None:
    assert repo.read_regular("snapshot", path) == expected
    assert repo.read_regular_many("snapshot", [path]) == {path: repo.read_regular("snapshot", path)}


@pytest.mark.parametrize(
    ("path", "mode"),
    [
        ("link", "120000"),
        ("gitlink", "160000"),
        ("directory", "040000"),
        ("link/file", "120000"),
        ("gitlink/file", "160000"),
        ("plain/file", "100644"),
        ("executable/file", "100755"),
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
    with pytest.raises(NotRegularFile) as batch:
        repo.read_regular_many("snapshot", [path])
    assert vars(batch.value) == vars(error)
    assert str(batch.value) == str(error)


@pytest.mark.parametrize("path", ["absent", "directory/absent"])
def test_read_regular_preserves_missing_path_result(repo: RealRepo, path: str) -> None:
    assert repo.read_regular("snapshot", path) is None
    assert repo.read_regular_many("snapshot", [path]) == {path: repo.read_regular("snapshot", path)}


@pytest.mark.parametrize("path", ["", "../plain", ".git/config", "directory//file", "plain\n", "/plain"])
def test_read_regular_validates_repository_paths(repo: RealRepo, path: str) -> None:
    with pytest.raises(ValueError):
        repo.read_regular("snapshot", path)
    with pytest.raises(ValueError):
        repo.read_regular_many("snapshot", ["plain", path])


@pytest.mark.parametrize("size", [100])
def test_read_regular_many_uses_four_git_calls_independent_of_path_count(repo: RealRepo, size: int) -> None:
    paths = [f"directory/file-{i}" for i in range(size)]
    paths += ["plain", "plain", "executable", "name\udcff", "directory\udcff/file", "absent"]
    contents = {f"directory/file-{i}": b"exact\x00\xff\r\n" if i % 2 else b"" for i in range(size)}
    contents.update(dict.fromkeys(["plain", "executable", "name\udcff", "directory\udcff/file"], b"exact\x00\xff\r\n"))
    expected = {path: contents.get(path) for path in paths}
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    assert repo.read_regular_many("snapshot", paths) == expected
    assert len(calls) == 4
    assert calls[0][0] == "rev-parse"
    assert "ls-tree" in calls[1]
    assert calls[2:] == [("cat-file", "--batch"), ("cat-file", "--batch")]


def test_read_regular_many_handles_twenty_thousand_long_paths(repo: RealRepo) -> None:
    paths = [f"{i:040d}/" + "f" * 39 for i in range(20000)]
    blob = repo.run(repo.path, "hash-object", "-w", "--stdin", stdin="content").out.strip()
    subtree = repo.run(repo.path, "mktree", stdin=f"100644 blob {blob}\t{'f' * 39}\n").out.strip()
    tree = repo.run(repo.path, "mktree", stdin="".join(f"040000 tree {subtree}\t{i:040d}\n" for i in range(20000))).out.strip()
    revision = repo.commit_tree(tree, [], "large batch")
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    assert repo.read_regular_many(revision, paths) == dict.fromkeys(paths, b"content")
    assert len(calls) == 4


@pytest.mark.parametrize("depth", [5])
def test_read_regular_many_call_bound_depends_only_on_depth(repo: RealRepo, depth: int) -> None:
    blob = repo.run(repo.path, "hash-object", "-w", "--stdin", stdin="content").out.strip()
    tree = repo.run(repo.path, "mktree", stdin=f"100644 blob {blob}\tfile\n").out.strip()
    for _ in range(depth - 1):
        tree = repo.run(repo.path, "mktree", stdin=f"040000 tree {tree}\tdir\n").out.strip()
    revision = repo.commit_tree(tree, [], "nested batch")
    path = "dir/" * (depth - 1) + "file"
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    assert repo.read_regular_many(revision, [path, path]) == {path: b"content"}
    assert len(calls) == depth + 2
    assert calls[0][0] == "rev-parse"
    assert all(call == ("cat-file", "--batch") for call in calls[2:])


@pytest.mark.parametrize(("paths", "count"), [([], 1), (["absent"], 2), (["absent", "directory/absent"], 3)])
def test_read_regular_many_skips_unneeded_git_calls(repo: RealRepo, paths: list[str], count: int) -> None:
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    assert repo.read_regular_many("snapshot", paths) == dict.fromkeys(paths)
    assert len(calls) == count
    assert sum("cat-file" in call for call in calls) == max(0, count - 2)


def test_read_regular_many_raises_for_a_listed_missing_blob(repo: RealRepo) -> None:
    tree = repo.run(repo.path, "mktree", "--missing", stdin=f"100644 blob {'1' * 40}\tmissing\n").out.strip()
    revision = repo.commit_tree(tree, [], "missing blob")
    with pytest.raises(GitUnavailable):
        repo.read_regular(revision, "missing")
    with pytest.raises(GitUnavailable):
        repo.read_regular_many(revision, ["absent", "missing"])


def test_read_regular_many_ignores_unavailable_unrelated_subtrees(repo: RealRepo) -> None:
    subtree = repo.run(repo.path, "rev-parse", "snapshot:directory").out.strip()
    tree = repo.run(
        repo.path,
        "mktree",
        "--missing",
        stdin=f"040000 tree {'1' * 40}\tbroken\n040000 tree {subtree}\tgood\n",
    ).out.strip()
    revision = repo.commit_tree(tree, [], "unrelated missing subtree")
    paths = ["good/file", "good/file-0", "absent", "good/file"]
    expected = {path: repo.read_regular(revision, path) for path in paths}
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    assert repo.read_regular_many(revision, paths) == expected
    assert len(calls) == 4


def test_read_regular_many_requests_each_shared_blob_once(repo: RealRepo, monkeypatch: pytest.MonkeyPatch) -> None:
    original = RealRepo.run
    requests: list[str] = []

    def run(
        self: RealRepo,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done:
        if args == ("cat-file", "--batch"):
            assert stdin is not None
            requests.extend(stdin.splitlines())
        return original(self, cwd, *args, pin=pin, stdin=stdin, env=env, timeout=timeout)

    monkeypatch.setattr(RealRepo, "run", run)
    assert repo.read_regular_many("snapshot", ["plain", "executable", "plain"]) == {
        "plain": b"exact\x00\xff\r\n",
        "executable": b"exact\x00\xff\r\n",
    }
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("listing", "surface", "width"),
    [
        (listing, surface, width)
        for listing in [
            "120000 blob {oid}\tx\x00100644 blob {second}\tx\0",
            "120000 blob {oid}\tdir/x\x00100644 blob {second}\tdir/x\0",
            "120000 blob {oid}\tx\x00100644 blob {second}\tx/y\0",
            "100644 blob {second}\tx/y\x00120000 blob {oid}\tx\0",
            "100644 blob {oid}\tx\x00100644 blob {second}\tx/y\0",
            "100644 blob {second}\tx/y\x00100644 blob {oid}\tx\0",
            "160000 commit {oid}\tdir/x\x00100644 blob {second}\tdir/x/y/z\0",
            "100644 blob {second}\tdir/x/y/z\x00160000 commit {oid}\tdir/x\0",
            "100644 blob {oid}\t\0",
            "100644 blob {oid}\ta//b\0",
            "100644 blob {oid}\t/x\0",
            "100644 blob {oid}\tx/\0",
            "100644 blob {oid}\ta\0b\0",
            "100600 blob {oid}\tx\0",
            "100644 blob {oid}\tx",
            "100644 blob {oid}\t",
            "broken\0",
            "{entry}garbage",
            "{entry}\0",
            "100644 blob {short}\tx\0",
            "100644 blob {long}\tx\0",
            "100644 blob {other}\tx\0",
            "100644 blob {invalid}\tx\0",
            "040000 blob {oid}\tx\0",
        ]
        for surface in ("single", "files", "batch", "ignore-rules")
        for width in (40, 64)
        if (
            surface in {"single", "files"}
            and (width == 40 or any(token in listing for token in ("{short}", "{long}", "{other}", "{invalid}")))
        )
        or (surface in {"batch", "ignore-rules"} and listing == "100644 blob {oid}\tx")
    ],
)
def test_revision_reads_refuse_malformed_listings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int, surface: str, listing: str
) -> None:
    apply_hermetic_env(monkeypatch, config={})
    oid = "a" * width
    entry = f"100644 blob {oid}\tx\0"
    raw = listing.format(
        oid=oid,
        second="b" * width,
        entry=entry,
        short=oid[:-1],
        long=oid + "a",
        other="a" * (64 if width == 40 else 40),
        invalid="g" * width,
    ).encode()

    def capture(argv: list[str], **kwargs: object) -> stream_proc.Captured:
        if "rev-parse" in argv:
            output = f"{oid}\n".encode()
        elif "ls-tree" in argv:
            output = raw
        elif "status" in argv:
            output = b"? untracked\0"
        else:
            assert "cat-file" in argv
            output = f"{oid} blob 7\nregular\n".encode()
        return stream_proc.Captured(0, output, b"", 0.0, False)

    monkeypatch.setattr(stream_proc, "capture", capture)
    reader = RealRepo(tmp_path, ambient=dict(os.environ))
    with pytest.raises(GitUnavailable, match="tree"):
        if surface == "batch":
            reader.read_regular_many("snapshot", ["x"])
        elif surface == "single":
            reader.read_regular("snapshot", "x")
        elif surface == "ignore-rules":
            reader.worktree(tmp_path).dirty("snapshot")
        else:
            tree = reader.tree("snapshot")
            assert tree is not None
            _ = tree.files


@pytest.mark.parametrize("width", [40, 64])
def test_tree_files_preserves_recursive_listing_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    apply_hermetic_env(monkeypatch, config={})
    oid = "a" * width
    paths = ["a", "dir/a", "dir/nested/file", "dir/z", "z"]

    def capture(argv: list[str], **kwargs: object) -> stream_proc.Captured:
        if "rev-parse" in argv:
            output = f"{oid}\n".encode()
        else:
            assert "ls-tree" in argv
            output = "".join(f"100644 blob {oid}\t{path}\0" for path in paths).encode()
        return stream_proc.Captured(0, output, b"", 0.0, False)

    monkeypatch.setattr(stream_proc, "capture", capture)
    tree = RealRepo(tmp_path, ambient=dict(os.environ)).tree("snapshot")
    assert tree is not None
    assert list(tree.files) == paths


@pytest.mark.parametrize("width", [40, 64])
@pytest.mark.parametrize("surface", ["single", "files"])
def test_revision_listings_preserve_distinct_non_utf8_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int, surface: str
) -> None:
    apply_hermetic_env(monkeypatch, config={})
    oid = "a" * width
    first, second = "b" * width, "c" * width
    paths = ["name\udcfe", "name\udcff", "folder\udcfe/name\udcff"]

    def capture(argv: list[str], **kwargs: object) -> stream_proc.Captured:
        if "rev-parse" in argv:
            output = f"{oid}\n".encode()
        elif "ls-tree" in argv:
            if "-r" in argv:
                entries = [("100644", first, paths[0]), ("100755", second, paths[1]), ("100644", first, paths[2])]
            elif argv[-1] == "folder\udcfe":
                entries = [("040000", second, "folder\udcfe")]
            elif argv[-1] == "name\udcff" and second in argv:
                entries = [("100644", first, "name\udcff")]
            else:
                entries = [("100644", first, paths[0]), ("100755", second, paths[1])]
            output = "".join(f"{mode} {'tree' if mode == '040000' else 'blob'} {sha}\t{path}\0" for mode, sha, path in entries).encode(
                "utf-8", "surrogateescape"
            )
        else:
            assert "cat-file" in argv
            output = b"first" if argv[-1] == first else b"second"
        return stream_proc.Captured(0, output, b"", 0.0, False)

    monkeypatch.setattr(stream_proc, "capture", capture)
    reader = RealRepo(tmp_path, ambient=dict(os.environ))
    if surface == "single":
        assert [reader.read_regular("snapshot", path) for path in paths] == [b"first", b"second", b"first"]
    else:
        tree = reader.tree("snapshot")
        assert tree is not None
        assert tree.files == {paths[0]: ("100644", first), paths[1]: ("100755", second), paths[2]: ("100644", first)}


@pytest.mark.parametrize(
    ("folder", "rules", "untracked", "matched", "width"),
    [
        (folder, rules, untracked, matched, width)
        for folder, rules, untracked, matched in [
            (b"d\xff", b"*.tmp\n", b"untracked", False),
            (b"d\xff", b"*.tmp\n", b"d\xff/ignored.tmp", True),
            (b"d\xff", b"name\xfe.tmp\n", b"d\xff/name\xfe.tmp", True),
            (b"d\xff*", b"*.tmp\n", b"d\xffother/x.tmp", False),
            (b"d\xff*", b"*.tmp\n", b"d\xff*/deep/x.tmp", True),
            ("dü*".encode(), b"*.tmp\n", "düother/x.tmp".encode(), False),
            ("dü*".encode(), b"*.tmp\n", "dü*/x.tmp".encode(), True),
            (b"d[ab]", b"*.tmp\n", b"da/x.tmp", False),
            (b"d[ab]", b"*.tmp\n", b"d[ab]/x.tmp", True),
            (b"!dir", b"*.tmp\n", b"!dir/x.tmp", True),
            (b"#dir", b"*.tmp\n", b"#dir/x.tmp", True),
            (b"d?", b"*.tmp\n", b"dx/x.tmp", False),
            (b"d?", b"*.tmp\n", b"d?/x.tmp", True),
            (b"d\\x", b"*.tmp\n", b"dx/x.tmp", False),
            (b"d\\x", b"*.tmp\n", b"d\\x/x.tmp", True),
            (b"dir  ", b"*.tmp\n", b"dir  /x.tmp", True),
            (b"ordinary", b"/x.tmp\n*.log\n!keep.log\n", b"ordinary/deep/x.tmp", False),
            (b"ordinary", b"/x.tmp\n*.log\n!keep.log\n", b"ordinary/x.tmp", True),
            (b"ordinary", b"/x.tmp\n*.log\n!keep.log\n", b"ordinary/deep/x.log", True),
            (b"ordinary", b"/x.tmp\n*.log\n!keep.log\n", b"ordinary/deep/keep.log", False),
            (b"d\xff\n*.tmp\nx", b"*.tmp\n", b"outside/x.tmp", False),
            (b"d\xff\r*.tmp\rx", b"*.tmp\n", b"outside/x.tmp", False),
        ]
        for width in (40, 64)
        if width == 40 or (folder, untracked) in {(b"d\xff", b"d\xff/ignored.tmp"), (b"ordinary", b"ordinary/x.tmp")}
    ],
)
@needs_raw_names
def test_dirty_base_ignore_rules_preserve_non_utf8_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, width: int, folder: bytes, rules: bytes, untracked: bytes, matched: bool
) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("Reader", "reader@example.invalid"), home=tmp_path / "home")
    root = tmp_path / "repo"
    root.mkdir()
    reader = RealRepo(root, ambient=dict(os.environ))
    reader.run(root, "init", "-q", f"--object-format={'sha1' if width == 40 else 'sha256'}")
    blob = reader.run(root, "hash-object", "-w", "--stdin", stdin=rules.decode("utf-8", "surrogateescape")).out.strip()
    subtree = reader.run(root, "mktree", stdin=f"100644 blob {blob}\t.gitignore\n").out.strip()
    tree_id = reader.run(root, "mktree", "-z", stdin=f"040000 tree {subtree}\t{os.fsdecode(folder)}\0").out.strip()
    base = reader.commit_tree(tree_id, [], "base ignore rules")
    path = os.fsdecode(untracked)
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"untracked content")

    tree = reader.tree(base)
    assert tree is not None
    assert [os.fsencode(name) for name in tree.files] == [folder + b"/.gitignore"]
    assert tree.read(os.fsdecode(folder + b"/.gitignore")) == rules
    if b"\n" in folder or b"\r" in folder:
        with pytest.raises(GitUnavailable) as caught:
            reader.worktree(root).dirty(base)
        assert repr(os.fsdecode(folder + b"/.gitignore")) in str(caught.value)
        assert "cannot represent" in str(caught.value)
        return
    dirty = reader.worktree(root).dirty(base)
    assert tuple(os.fsencode(name) for name in dirty.untracked) == (untracked,)
    assert {os.fsencode(name) for name in dirty.base_ignored} == ({untracked} if matched else set())
    assert dirty.meaningful is not matched


@pytest.mark.parametrize("width", [40, 64])
def test_read_regular_refuses_slash_in_immediate_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, width: int) -> None:
    test_revision_reads_refuse_malformed_listings(tmp_path, monkeypatch, width, "single", "100644 blob {oid}\ta/b\0")


@pytest.mark.parametrize("paths", [["directory", "link/file"], ["link/file", "directory"], ["plain/file", "gitlink"]])
def test_read_regular_many_refuses_first_nonregular_path_in_input_order(repo: RealRepo, paths: list[str]) -> None:
    with pytest.raises(NotRegularFile) as single:
        repo.read_regular("snapshot", paths[0])
    with pytest.raises(NotRegularFile) as batch:
        repo.read_regular_many("snapshot", ["absent", "plain", *paths])
    assert vars(batch.value) == vars(single.value)


@pytest.mark.parametrize(
    ("reverse", "refusal", "unavailable"),
    [
        (False, "link", "broken/file"),
        (True, "link", "broken/file"),
        (False, "good/link", "good/broken/file"),
        (True, "good/link/file", "missing"),
    ],
)
def test_read_regular_many_orders_refusals_and_unavailable_objects(repo: RealRepo, reverse: bool, refusal: str, unavailable: str) -> None:
    missing = "1" * 40
    link = repo.run(repo.path, "rev-parse", "snapshot:link").out.strip()
    entries = f"120000 blob {link}\tlink\n040000 tree {missing}\tbroken\n100644 blob {missing}\tmissing\n"
    subtree = repo.run(repo.path, "mktree", "--missing", stdin=entries).out.strip()
    tree = repo.run(repo.path, "mktree", "--missing", stdin=entries + f"040000 tree {subtree}\tgood\n").out.strip()
    revision = repo.commit_tree(tree, [], "ordered failures")
    paths = [unavailable, refusal] if reverse else [refusal, unavailable]
    if reverse:
        with pytest.raises(GitUnavailable, match=missing):
            repo.read_regular_many(revision, ["absent", *paths])
    else:
        with pytest.raises(NotRegularFile) as caught:
            repo.read_regular_many(revision, ["absent", *paths])
        assert caught.value.path == refusal
        assert caught.value.mode == "120000"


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
    assert reader.read_regular_many(revision, ["plain", "absent", "directory/file"]) == {
        path: reader.read_regular(revision, path) for path in ["plain", "absent", "directory/file"]
    }
    for path in ["directory", "plain/file"]:
        with pytest.raises(NotRegularFile) as single:
            reader.read_regular(revision, path)
        with pytest.raises(NotRegularFile) as batch:
            reader.read_regular_many(revision, ["absent", path, "plain/file", "directory"])
        assert vars(batch.value) == vars(single.value)
    with pytest.raises(ValueError):
        reader.read_regular_many(revision, ["plain", "../plain"])
    with pytest.raises(MissingRevision):
        reader.read_regular_many("unknown-revision", ["plain"])
    with pytest.raises(ValueError):
        reader.read_regular_many("--all", ["plain"])
    assert reader.read_regular_many(revision, []) == {}
    with pytest.raises(MissingRevision):
        reader.read_regular_many("unknown-revision", [])


@pytest.mark.parametrize(
    ("implementation", "kind", "revision"),
    [
        (implementation, kind, revision)
        for implementation in ("real", "fake")
        for kind, revision in [("tree", "t"), ("blob", "t"), ("tree", "t^{commit}")]
    ],
)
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
    with pytest.raises(MissingRevision):
        reader.read_regular_many(revision, ["plain"])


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
        with pytest.raises(ValueError):
            repo.read_regular_many("HEAD", ["file", path])
    elif path == "folder" or path.startswith(("file/", "folder/file/")):
        with pytest.raises(NotRegularFile):
            repo.read_regular("HEAD", path)
        with pytest.raises(NotRegularFile):
            repo.read_regular_many("HEAD", [path])
    else:
        assert repo.read_regular("HEAD", path) == (data if path in {"file", "folder/file"} else None)
        assert repo.read_regular_many("HEAD", [path, "file", path]) == {path: repo.read_regular("HEAD", path), "file": data}
