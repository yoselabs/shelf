"""Commit diagnostics distinguish hook refusals from git's own failures."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
import stream_proc

from git_porcelain import GitUnavailable, HookRejected, Identity, IgnoredFilesWouldBeOverwritten, Pushed, RealRepo, Sha, real_write
from git_porcelain.real_done import Done
from git_porcelain.real_remote import classify_push
from git_porcelain.real_write import record_failure
from git_porcelain.testing import apply_hermetic_env
from git_porcelain.testing import git as _git

if TYPE_CHECKING:
    from git_porcelain.real import RealWorktree


def _park_listing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: bytes, ignored: bytes
) -> tuple[RealWorktree, list[list[str]], list[tuple[str, ...]]]:
    apply_hermetic_env(monkeypatch, config={})
    calls: list[list[str]] = []
    exclusions: list[tuple[str, ...]] = []

    def capture(argv: list[str], **kwargs: object) -> stream_proc.Captured:
        calls.append(argv)
        if "rev-parse" in argv:
            output = ("a" * 40 + "\n").encode()
        elif "ls-files" in argv:
            records = ignored.split(b"\0")
            output = b"\0".join([b"? " + record for record in records[:-1]] + ([b"? " + records[-1]] if records[-1] else [b""]))
        elif "ls-tree" in argv:
            output = listing
        else:
            assert "checkout" in argv
            output = b""
        return stream_proc.Captured(0, output, b"", 0.0, False)

    def exclude(wt: RealWorktree, patterns: list[str]) -> None:
        exclusions.append(tuple(patterns))

    monkeypatch.setattr(stream_proc, "capture", capture)
    monkeypatch.setattr(real_write, "exclude_worktree", exclude)
    return RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path), calls, exclusions


@pytest.mark.parametrize("subdirectory", [False, True])
@pytest.mark.parametrize("ignored_directory", [False, True])
def test_park_refuses_ignored_file_directory_collisions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, subdirectory: bool, ignored_directory: bool
) -> None:
    """shelf-ek4t: refuse both replacement shapes before exclusions or checkout."""
    apply_hermetic_env(monkeypatch, identity=Identity("Parker", "parker@example.invalid"))
    _git(tmp_path, "init", "-q")
    repo = RealRepo(tmp_path, ambient=dict(os.environ))
    blob = repo.run(tmp_path, "hash-object", "-w", "--stdin", stdin="destination contents").out.strip()
    entry = f"100644 blob {blob}\ta\n"
    if not ignored_directory:
        subtree = repo.run(tmp_path, "mktree", stdin=f"100644 blob {blob}\tchild\n").out.strip()
        entry = f"040000 tree {subtree}\ta\n"
    tree = repo.run(tmp_path, "mktree", stdin=entry).out.strip()
    if subdirectory:
        tree = repo.run(tmp_path, "mktree", stdin=f"040000 tree {tree}\tproject\n").out.strip()
    base = repo.commit_tree(tree, [], "destination")
    folder = tmp_path / "project" if subdirectory else tmp_path
    folder.mkdir(exist_ok=True)
    (folder / "anchor").write_text("tracked anchor")
    repo.run(tmp_path, "add", "--", str(folder / "anchor"))
    (tmp_path / ".gitignore").write_text("a\n")
    ignored = folder / "a"
    if ignored_directory:
        ignored.mkdir()
    content = ignored / "child" if ignored_directory else ignored
    content.write_bytes(b"irreplaceable ignored contents")
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    with pytest.raises(IgnoredFilesWouldBeOverwritten) as caught:
        repo.worktree(folder).park(base)
    prefix = "project/" if subdirectory else ""
    assert caught.value.paths == (prefix + ("a/" if ignored_directory else "a"),)
    assert not any("config" in call or "checkout" in call for call in calls)
    assert not (tmp_path / ".git/worktree-exclude").exists()
    assert content.read_bytes() == b"irreplaceable ignored contents"


@pytest.mark.parametrize("ignore_case", [False, True])
@pytest.mark.parametrize("ignored, tracked", [("A/", "a"), ("A", "a/b"), ("project/A/b/", "project/a/b")])
def test_park_compares_collisions_using_filesystem_case_sensitivity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignored: str, tracked: str, *, ignore_case: bool
) -> None:
    """shelf-ek4t: filesystem aliases collide, preserving the ignored spelling."""
    listing = b"100644 blob " + b"a" * 40 + b"\t" + tracked.encode() + b"\0"
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, listing, ignored.encode() + b"\0")
    exists = Path.exists
    probes: list[Path] = []

    def filesystem_exists(path: Path) -> bool:
        if path.parent == tmp_path and path.name != path.name.lower():
            probes.append(path)
            return ignore_case
        return exists(path)

    monkeypatch.setattr(Path, "exists", filesystem_exists)
    if ignore_case:
        with pytest.raises(IgnoredFilesWouldBeOverwritten) as caught:
            wt.park("base")
        assert caught.value.paths == (ignored,)
        assert ignored in str(caught.value)
        assert exclusions == []
        assert not any("checkout" in call for call in calls)
    else:
        assert wt.park("base") == "a" * 40
        assert exclusions == [("/" + ignored,)]
    assert len(probes) == 1
    assert list(tmp_path.iterdir()) == []


def test_park_probes_worktree_filesystem_through_symlink_parent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """shelf-ek4t: a symlink followed by '..' must not move the probe outside the checkout."""
    project = tmp_path / "repo" / "project"
    child = project / "child"
    child.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    link = outside / "link"
    link.symlink_to(child, target_is_directory=True)
    wt, _, _ = _park_listing(project, monkeypatch, b"", b"cache\0")
    exists = Path.exists
    probes: list[Path] = []

    def observe_probe(path: Path) -> bool:
        probes.append(path.parent.resolve(strict=True))
        return exists(path)

    monkeypatch.setattr(Path, "exists", observe_probe)
    assert wt.repo.worktree(link / "..").park("base") == "a" * 40
    assert probes == [project.resolve(strict=True)]
    assert list(project.iterdir()) == [child]
    assert list(outside.iterdir()) == [link]


def test_park_checks_and_checks_out_the_same_resolved_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """shelf-ek4t: a moving ref cannot change the destination after the collision check."""
    wt, calls, _ = _park_listing(tmp_path, monkeypatch, b"", b"cache\0")
    assert wt.park("moving-ref") == "a" * 40
    listing = next(call for call in calls if "ls-tree" in call)
    checkout = next(call for call in calls if "checkout" in call)
    assert listing[-1] == checkout[-1] == "a" * 40
    assert sum("moving-ref^{commit}" in call for call in calls) == 1


def test_park_from_subdirectory_refuses_ignored_readme_overwrite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("Parker", "parker@example.invalid"))
    _git(tmp_path, "init", "-q")
    repo = RealRepo(tmp_path, ambient=dict(os.environ))
    blob = repo.run(tmp_path, "hash-object", "-w", "--stdin", stdin="tracked readme").out.strip()
    subtree = repo.run(tmp_path, "mktree", stdin=f"100644 blob {blob}\tREADME.md\n").out.strip()
    tree = repo.run(tmp_path, "mktree", stdin=f"040000 tree {subtree}\tdocs\n").out.strip()
    base = repo.commit_tree(tree, [], "destination")
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "anchor").write_text("tracked anchor")
    repo.run(tmp_path, "add", "--", "docs/anchor")
    (tmp_path / ".gitignore").write_text("README.md\n")
    readme = folder / "README.md"
    readme.write_text("ignored work")
    calls: list[tuple[str, ...]] = []
    repo.observer = calls.append
    with pytest.raises(IgnoredFilesWouldBeOverwritten) as caught:
        repo.worktree(folder).park(base)
    assert caught.value.paths == ("docs/README.md",)
    assert not any("config" in call or "checkout" in call for call in calls)
    assert not (tmp_path / ".git/worktree-exclude").exists()
    assert readme.read_text() == "ignored work"


@pytest.mark.parametrize(
    "listing",
    [
        b"cache"[:-1],
        b"cache\0",
        b"100644 blob " + b"a" * 40 + b"\tcache",
        b"100644 blob " + b"a" * 39 + b"\tother\0",
        b"100644 tree " + b"a" * 40 + b"\tother\0",
        (b"100644 blob " + b"a" * 40 + b"\tother\0") * 2,
        b"100644 blob " + b"a" * 40 + b"\tother\0" + b"100644 blob " + b"a" * 40 + b"\tother/file\0",
    ],
)
def test_park_refuses_malformed_listing_before_exclusions_or_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: bytes
) -> None:
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, listing, b"cache\0")
    with pytest.raises(GitUnavailable, match="tree"):
        wt.park("base")
    assert exclusions == []
    assert not any("checkout" in call for call in calls)


@pytest.mark.parametrize(
    "ignored",
    [
        b"cache\0cache\0",
        b"/cache\0",
        b"a//cache\0",
        b"../cache\0",
        b"a/.git/cache\0",
        b"a\0a/b\0",
        b"a/b\0a\0",
        b"a/\0a/\0",
        b"a\0a/\0",
        b"a/\0a\0",
    ],
)
def test_park_uses_shared_ignored_path_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignored: bytes) -> None:
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, b"", ignored)
    with pytest.raises(GitUnavailable):
        wt.park("base")
    assert exclusions == []
    assert not any("checkout" in call for call in calls)


@pytest.mark.parametrize("ignored", [b"a/\0a/b\0", b"a/b\0a/\0"])
def test_park_accepts_directory_markers_with_contents(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignored: bytes) -> None:
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, b"", ignored)
    assert wt.park("base") == "a" * 40
    assert exclusions == [("/a/", "/a/b")]
    assert sum("checkout" in call for call in calls) == 1


@pytest.mark.parametrize("subdirectory", [False, True])
def test_park_accepts_real_git_directory_markers_with_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, subdirectory: bool
) -> None:
    apply_hermetic_env(monkeypatch, identity=Identity("Parker", "parker@example.invalid"))
    _git(tmp_path, "init", "-q")
    repo = RealRepo(tmp_path, ambient=dict(os.environ))
    tree = repo.run(tmp_path, "mktree", stdin="").out.strip()
    base = repo.commit_tree(tree, [], "destination")
    folder = tmp_path / "project" if subdirectory else tmp_path
    folder.mkdir(exist_ok=True)
    cache = folder / ".hypothesis"
    cache.mkdir()
    (cache / ".gitignore").write_text("*\n")
    content = cache / "value"
    content.write_bytes(b"ignored cache")
    raw = repo.run(folder, "ls-files", "-z", "-t", "--full-name", "-o", "-i", "--exclude-standard", "--directory").raw
    prefix = "project/" if subdirectory else ""
    records = raw.decode("utf-8", "surrogateescape").split("\0")
    assert f"? {prefix}.hypothesis/" in records
    assert f"? {prefix}.hypothesis/.gitignore" in records
    assert repo.worktree(folder).park(base) == base
    assert content.read_bytes() == b"ignored cache"


@pytest.mark.parametrize(
    "ignored",
    [b"cache"[:-1], b"other\0cache"[:-1], b"\0", b"\0other\0", b"other\0\0", b"/\0", b"///\0", b"other\0///\0"],
)
def test_park_refuses_malformed_ignored_listing_before_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignored: bytes) -> None:
    listing = b"100644 blob " + b"a" * 40 + b"\tcache\0"
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, listing, ignored)
    with pytest.raises(GitUnavailable, match="ls-files"):
        wt.park("base")
    assert exclusions == []
    assert not any("config" in call or "checkout" in call for call in calls)


@pytest.mark.parametrize(
    ("ignored", "tracked", "clash"),
    [
        (b"cache", b"other", False),
        (b"cache/", b"other/file", False),
        (b"cache", b"cache", True),
        (b"cache/", b"cache/file", True),
        (b"n\xfe", b"n\xff", False),
        (b"n\xfe/", b"n\xff/file", False),
        (b"n\xfe", b"n\xfe", True),
    ],
)
def test_park_keeps_ignored_names_losslessly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ignored: bytes, tracked: bytes, *, clash: bool
) -> None:
    listing = b"100644 blob " + b"a" * 40 + b"\t" + tracked + b"\0"
    wt, calls, exclusions = _park_listing(tmp_path, monkeypatch, listing, ignored + b"\0")
    if clash:
        with pytest.raises(IgnoredFilesWouldBeOverwritten) as caught:
            wt.park("base")
        assert caught.value.paths == (ignored.decode("utf-8", "surrogateescape"),)
        assert exclusions == []
        assert not any("checkout" in call for call in calls)
    else:
        assert wt.park("base") == "a" * 40
        assert exclusions == [("/" + ignored.decode("utf-8", "surrogateescape"),)]
        assert sum("checkout" in call for call in calls) == 1


def test_worktree_exclusions_preserve_non_utf8_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch, config={})
    target = tmp_path / "worktree-exclude"
    target.write_bytes(b"/existing\xff\n")
    calls: list[list[str]] = []

    def capture(argv: list[str], **kwargs: object) -> stream_proc.Captured:
        calls.append(argv)
        output = str(tmp_path).encode() + b"\n" if "rev-parse" in argv else b""
        return stream_proc.Captured(0, output, b"", 0.0, False)

    monkeypatch.setattr(stream_proc, "capture", capture)
    wt = RealRepo(tmp_path, ambient=dict(os.environ)).worktree(tmp_path)
    real_write.exclude_worktree(wt, ["/n\udcfe", "/n\udcff"])
    real_write.exclude_worktree(wt, ["/n\udcfe", "/n\udcff"])
    assert target.read_bytes() == b"/existing\xff\n/n\xfe\n/n\xff\n"
    assert sum("config" in call for call in calls) == 4


@pytest.mark.parametrize(
    ("rows", "hook", "kind"),
    [
        (b"", True, "HookRejected"),
        (b"!\tHEAD:refs/heads/main\t[remote rejected] (hook declined)\n", True, "RemoteRejected"),
        (b"!\tHEAD:refs/heads/main\t[rejected] (non-fast-forward)\n", False, "RefRejected"),
        (b"!\tHEAD:refs/heads/main\t[rejected] (fetch first)\n", False, "RefRejected"),
        (b"!\tHEAD:refs/heads/main\t[rejected] (stale info)\n", False, "RefRejected"),
        (b"!\tHEAD:refs/heads/main\t[rejected] (policy)\n", False, "RemoteRejected"),
        (
            b"=\tHEAD:refs/heads/one\t[up to date]\n!\tHEAD:refs/heads/main\t[rejected] (stale info)\n",
            False,
            "RemoteRejected",
        ),
    ],
)
@pytest.mark.parametrize("diagnostic", ["", "error: nope", "remote: rejected by a hook\n" + "detail\n" * 200])
def test_push_classification_uses_ref_rows_and_hook_evidence(rows: bytes, *, hook: bool, kind: str, diagnostic: str) -> None:
    done = Done(1, rows, diagnostic, hooks=("pre-push",) if hook else (), hook_exits=(("pre-push", 1),) if hook else ())
    result = classify_push(done, Sha("a" * 40))
    assert type(result).__name__ == kind
    assert result.output == (rows.decode() + diagnostic).strip()
    assert not isinstance(result, Pushed)
    assert len(result.tail) <= 600


def test_failed_push_summary_alone_is_not_hook_evidence() -> None:
    done = Done(1, b"", "error: failed to push some refs\n" + "detail\n" * 200)
    with pytest.raises(GitUnavailable) as caught:
        classify_push(done, Sha("a" * 40))
    assert caught.value.output == done.err.strip()


@pytest.mark.parametrize(
    "diagnostic",
    [
        (
            "error: Committing is not possible because you have unmerged files.\n"
            "hint: Fix them up.\nfatal: Exiting because of an unresolved conflict."
        ),
        "error: gpg failed to sign the data\nfatal: failed to write commit object",
        "fatal: empty ident name (for <>) not allowed",
        "Author identity unknown\nPlease tell me who you are.",
        "fatal: You have nothing to amend.",
        "fatal: cannot open COMMIT_EDITMSG: Permission denied",
        "error: unable to sign commit\nfatal: failed to write commit object",
        "error: cannot commit\nAdditional git diagnostic context",
        "On branch main\n\nChanges not staged for commit:\n  modified: a\nno changes added to commit",
    ],
)
@pytest.mark.parametrize("hooks", [False, True])
def test_git_commit_failures_are_never_hook_rejections(diagnostic: str, *, hooks: bool) -> None:
    with pytest.raises(GitUnavailable) as caught:
        record_failure(["commit"], Done(1, b"", diagnostic), hooks=hooks)
    assert caught.value.output == diagnostic
    assert diagnostic in str(caught.value)


@pytest.mark.parametrize("diagnostic", ["pre-commit refused", "hook declined", "hook failed", "hook rejected", "policy says no"])
@pytest.mark.parametrize("hooks", [False, True])
def test_hook_rejection_requires_positive_output(diagnostic: str, *, hooks: bool) -> None:
    if not hooks:
        with pytest.raises(GitUnavailable):
            record_failure(["commit"], Done(1, b"", diagnostic), hooks=hooks)
        return
    result = record_failure(["commit"], Done(1, b"", diagnostic), hooks=hooks)
    assert isinstance(result, HookRejected)
    assert result.output == diagnostic


def test_silent_commit_failure_has_no_positive_hook_match() -> None:
    with pytest.raises(GitUnavailable):
        record_failure(["commit"], Done(1, b"", ""), hooks=True)


def test_commit_failure_preserves_complete_stdout_and_stderr() -> None:
    stdout = "output\n" * 200
    stderr = "error: gpg failed to sign the data\n" + "detail\n" * 200
    with pytest.raises(GitUnavailable) as caught:
        record_failure(["commit"], Done(1, stdout.encode(), stderr), hooks=True)
    assert caught.value.output == (stdout + stderr).strip()
    assert caught.value.output in str(caught.value)
