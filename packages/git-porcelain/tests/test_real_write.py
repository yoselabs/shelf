"""Commit diagnostics distinguish hook refusals from git's own failures."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
import stream_proc

from git_porcelain import GitUnavailable, HookRejected, IgnoredFilesWouldBeOverwritten, Pushed, RealRepo, Sha, real_write
from git_porcelain.real_done import Done
from git_porcelain.real_remote import classify_push
from git_porcelain.real_write import record_failure
from git_porcelain.testing import apply_hermetic_env

if TYPE_CHECKING:
    from pathlib import Path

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
            output = ignored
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
