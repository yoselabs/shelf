from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

import git_porcelain as git
from git_porcelain import GitError, GitUnavailable, Identity, RealRepo, RemoteError
from git_porcelain.history import _known
from git_porcelain.testing import apply_hermetic_env
from git_porcelain.testing import git as _git

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence


@pytest.mark.parametrize(
    "listing",
    [
        b"H 100644 " + b"a" * 40 + b" 0\tfile",
        (b"H 100644 " + b"a" * 40 + b" 0\tfile\0") * 2,
        b"H 100644 " + b"a" * 40 + b" 0\tfi\0le\0",
    ],
    ids=["truncated", "duplicate", "nul"],
)
def test_known_refuses_malformed_listings(tmp_path: Path, git_process: Callable[..., None], listing: bytes) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(argv, 0, listing if "ls-files" in argv else b"\n", b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        _known(tmp_path, ["file"], [], dict(os.environ))


def test_known_preserves_literal_names(tmp_path: Path, git_process: Callable[..., None]) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = b"H 100644 " + b"a" * 40 + b" 0\tfolder/raw\xfe\0? folder/raw\xff\0" if "ls-files" in argv else b"\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    assert _known(tmp_path, ["folder/raw\udcfe"], [], dict(os.environ)) == (["folder/raw\udcfe"], False)
    assert _known(tmp_path, ["folder/raw\udcff"], [], dict(os.environ)) == (["folder/raw\udcff"], True)


def test_known_accepts_relative_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    _seed(root)
    monkeypatch.chdir(tmp_path)
    assert _known(Path("project"), ["seed.md"], [], dict(os.environ)) == (["seed.md"], False)


@pytest.mark.parametrize("reverse", [False, True])
def test_known_keeps_file_directory_replacements(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reverse: bool) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    folder = root / "a"
    if reverse:
        folder.mkdir()
        (folder / "b").write_bytes(b"indexed")
    else:
        folder.write_bytes(b"indexed")
    _git(root, "add", ".")
    if reverse:
        (folder / "b").unlink()
        folder.rmdir()
        folder.write_bytes(b"untracked")
    else:
        folder.unlink()
        folder.mkdir()
        (folder / "b").write_bytes(b"untracked")
    assert _known(root, ["a"], [], dict(os.environ)) == (["a"], True)


def test_known_keeps_unmerged_stage_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    _seed(root)
    oid = _git(root, "rev-parse", "HEAD:seed.md").strip()
    RealRepo(root, ambient=dict(os.environ)).run(
        root, "update-index", "--index-info", stdin="".join(f"100644 {oid} {stage}\tconflict\n" for stage in (1, 2, 3))
    )
    assert _known(root, ["conflict"], [], dict(os.environ)) == (["conflict"], False)


@pytest.mark.parametrize(
    "tag",
    [
        "R",
    ],
)
def test_known_refuses_tags_not_requested(tmp_path: Path, git_process: Callable[..., None], tag: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = f"{tag} 100644 {'a' * 40} 0\ta\0".encode() if "ls-files" in argv else b"\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        _known(tmp_path, ["a"], [], dict(os.environ))


@pytest.mark.parametrize("path", ["a", "a/"])
def test_known_refuses_exact_cross_source_duplicates(tmp_path: Path, git_process: Callable[..., None], path: str) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raw = f"? {path}\0H 100644 {'a' * 40} 0\ta\0".encode() if "ls-files" in argv else b"\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    with pytest.raises(GitUnavailable):
        _known(tmp_path, ["a"], [], dict(os.environ))


def test_known_accepts_parent_paths_from_a_subdirectory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    _seed(root)
    subdir = root / "src"
    subdir.mkdir()
    assert _known(subdir, [":(literal)../seed.md"], [], dict(os.environ)) == ([":(literal)../seed.md"], False)


def _init(path: Path, *, identity: bool = True) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "main")
    if identity:
        _git(path, "config", "user.email", "t@example.com")
        _git(path, "config", "user.name", "Tester")
    return path


def _seed(repo: Path) -> None:
    (repo / "seed.md").write_text("seed\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "seed")


ROBIN = Identity("Robin Vale", "robin@example.com")
BOT = Identity("a2kay", "a2kay@example.invalid")


@pytest.mark.parametrize("paths", [[""], ["wanted.md", ""]])
def test_commit_paths_refuses_empty_values_before_any_git_call(tmp_path: Path, git_process: Callable[..., None], paths: list[str]) -> None:
    calls: list[list[str]] = []

    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        assert not any(command in argv for command in ("add", "commit")), "invalid paths reached a write operation"
        raw = b"? wanted.md\0? unrelated.md\0" if "ls-files" in argv else b"\n"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    git_process(process)
    with pytest.raises(ValueError, match="empty"):
        git.commit_paths(tmp_path, paths, "save", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    assert calls == []


@pytest.mark.parametrize("selection", ["wanted.md", "", b"wanted.md", ["wanted.md", "bad\0."]])
def test_commit_paths_refuses_unsafe_selection_shapes(tmp_path: Path, git_process: Callable[..., None], selection: object) -> None:
    def process(argv: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        pytest.fail("invalid selection reached Git")

    git_process(process)
    with pytest.raises((ValueError, TypeError)):
        git.commit_paths(tmp_path, cast("Sequence[str]", selection), "save", author=ROBIN, committer=BOT, ambient=dict(os.environ))


def test_commit_paths_materializes_iterator_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    _seed(root)
    (root / "wanted.md").write_bytes(b"wanted")
    (root / "unrelated.md").write_bytes(b"leave alone")
    selection = cast("Sequence[str]", iter(["wanted.md"]))
    assert git.commit_paths(root, selection, "save", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is not None
    assert _git(root, "show", "--name-only", "--format=").splitlines() == ["wanted.md"]


def test_commit_paths_dot_intentionally_selects_the_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    root = _init(tmp_path / "project")
    _seed(root)
    (root / "wanted.md").write_bytes(b"wanted")
    (root / "unrelated.md").write_bytes(b"intentionally included")
    assert git.commit_paths(root, ["."], "save directory", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is not None
    assert _git(root, "show", "--name-only", "--format=").splitlines() == ["unrelated.md", "wanted.md"]


def test_commit_paths_commits_only_the_named_paths(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    (repo / "b.md").write_text("b\n", encoding="utf-8")

    sha = git.commit_paths(repo, ["a.md"], "write a", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert sha is not None
    assert _git(repo, "show", "--name-only", "--format=", sha).split() == ["a.md"]
    assert "b.md" in git.dirty_rels(repo, ambient=dict(os.environ))


def test_commit_paths_ignores_what_was_already_staged_elsewhere(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "hand.md").write_text("staged by hand\n", encoding="utf-8")
    _git(repo, "add", "hand.md")
    (repo / "a.md").write_text("a\n", encoding="utf-8")

    sha = git.commit_paths(repo, ["a.md"], "write a", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert sha is not None
    assert _git(repo, "show", "--name-only", "--format=", sha).split() == ["a.md"]
    assert "hand.md" in _git(repo, "diff", "--cached", "--name-only")


def test_commit_paths_records_a_deletion_and_a_rename(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "old.md").write_text("body\n" * 20, encoding="utf-8")
    git.commit_paths(repo, ["old.md"], "add", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    (repo / "old.md").rename(repo / "new.md")
    (repo / "seed.md").unlink()

    sha = git.commit_paths(repo, ["old.md", "new.md", "seed.md"], "move and delete", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert sha is not None
    status = _git(repo, "show", "-M", "--name-status", "--format=", sha).split("\n")
    assert any(line.startswith("R") and "old.md" in line and "new.md" in line for line in status)
    assert any(line.startswith("D") and "seed.md" in line for line in status)
    assert git.dirty_rels(repo, ambient=dict(os.environ)) == []


def test_commit_paths_returns_none_when_nothing_changed(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    assert git.commit_paths(repo, ["seed.md", "missing.md"], "noop", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is None
    assert git.commit_paths(repo, [], "noop", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is None


def test_commit_paths_writes_trailers_author_and_committer(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "a.md").write_text("a\n", encoding="utf-8")

    sha = git.commit_paths(
        repo,
        ["a.md"],
        "create note/a",
        trailers=[("A2kay-Entity", "kay://entity/note/a"), ("A2kay-Trace", "t1")],
        author=ROBIN,
        committer=BOT,
        ambient=dict(os.environ),
    )

    assert sha is not None
    fmt = _git(repo, "show", "-s", "--format=%an|%ae|%cn|%ce|%s", sha).strip()
    assert fmt == "Robin Vale|robin@example.com|a2kay|a2kay@example.invalid|create note/a"
    trailers = _git(repo, "show", "-s", "--format=%(trailers:only,unfold)", sha)
    assert "A2kay-Entity: kay://entity/note/a" in trailers
    assert "A2kay-Trace: t1" in trailers


def test_commit_paths_commits_without_any_configured_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = _init(tmp_path / "repo", identity=False)
    (repo / "a.md").write_text("a\n", encoding="utf-8")

    assert git.commit_paths(repo, ["a.md"], "first", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is not None


def test_commit_paths_skips_a_failing_pre_commit_hook(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    (repo / "a.md").write_text("a\n", encoding="utf-8")

    assert git.commit_paths(repo, ["a.md"], "write", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is not None


def test_commit_paths_handles_non_ascii_paths(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    rel = "Люди/робин.md"
    (repo / "Люди").mkdir()
    (repo / rel).write_text("x\n", encoding="utf-8")

    assert git.dirty_rels(repo, ambient=dict(os.environ)) == [rel]
    assert git.commit_paths(repo, [rel], "write", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is not None
    assert git.dirty_rels(repo, ambient=dict(os.environ)) == []


def test_commit_paths_raises_when_the_index_is_locked(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / ".git" / "index.lock").write_text("", encoding="utf-8")
    (repo / "a.md").write_text("a\n", encoding="utf-8")

    with pytest.raises(GitError):
        git.commit_paths(repo, ["a.md"], "write", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    assert (repo / ".git" / "index.lock").exists()


def test_status_tells_tracked_from_untracked(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "seed.md").write_text("changed\n", encoding="utf-8")
    (repo / "new.md").write_text("new\n", encoding="utf-8")

    by_path = {e.path: e for e in git.status(repo, ambient=dict(os.environ))}

    assert by_path["seed.md"].tracked is True
    assert by_path["new.md"].tracked is False


def test_status_reports_a_staged_rename_with_its_origin(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    _git(repo, "mv", "seed.md", "moved.md")

    entries = git.status(repo, ambient=dict(os.environ))

    assert [(e.path, e.orig_path) for e in entries] == [("moved.md", "seed.md")]


def test_log_grep_finds_commits_by_trailer_across_a_move(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    uri = "kay://entity/note/robin"
    (repo / "robin.md").write_text("v1\n", encoding="utf-8")
    first = git.commit_paths(
        repo, ["robin.md"], "create", trailers=[("A2kay-Entity", uri)], author=ROBIN, committer=BOT, ambient=dict(os.environ)
    )
    (repo / "robin.md").rename(repo / "robin-vale.md")
    second = git.commit_paths(
        repo, ["robin.md", "robin-vale.md"], "move", trailers=[("A2kay-Entity", uri)], author=ROBIN, committer=BOT, ambient=dict(os.environ)
    )
    (repo / "other.md").write_text("x\n", encoding="utf-8")
    git.commit_paths(
        repo,
        ["other.md"],
        "other",
        trailers=[("A2kay-Entity", "kay://entity/note/other")],
        author=ROBIN,
        committer=BOT,
        ambient=dict(os.environ),
    )

    found = git.log_grep(repo, f"^A2kay-Entity: {uri}$", limit=10, ambient=dict(os.environ))

    assert [c.sha for c in found] == [second, first]
    assert found[0].subject == "move"
    assert found[0].author == ROBIN
    assert ("A2kay-Entity", uri) in found[0].trailers
    assert set(found[0].paths) == {"robin.md", "robin-vale.md"}
    assert found[1].at.tzinfo is not None


def test_log_grep_on_an_empty_repo_is_empty(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    assert git.log_grep(repo, "anything", limit=5, ambient=dict(os.environ)) == []


def test_log_range_returns_every_commit_between_endpoints_oldest_first(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    base = git.head(repo, ambient=dict(os.environ))
    expected = []
    for index in range(25):
        _git(repo, "commit", "--allow-empty", "-qm", f"change {index}")
        expected.append(git.head(repo, ambient=dict(os.environ)))
    tip = expected[-1]
    _git(repo, "commit", "--allow-empty", "-qm", "after tip")

    found = git.log_range(repo, base, tip, ambient=dict(os.environ))

    assert [commit.sha for commit in found] == expected
    assert git.log_range(repo, tip, tip, ambient=dict(os.environ)) == []
    assert git.log_range(repo, tip, base, ambient=dict(os.environ)) == []


def test_log_range_preserves_commit_metadata_and_rename_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    base = git.head(repo, ambient=dict(os.environ))
    (repo / "seed.md").rename(repo / "moved.md")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2020-01-02T03:04:05+05:30")
    tip = git.commit_paths(
        repo,
        ["seed.md", "moved.md"],
        "move",
        trailers=[("Task", "one"), ("Task", "two")],
        author=ROBIN,
        committer=BOT,
        ambient=dict(os.environ),
    )
    assert tip is not None

    assert git.log_range(repo, base, tip, ambient=dict(os.environ)) == [
        git.Commit(
            sha=tip,
            at=datetime.fromisoformat("2020-01-02T03:04:05+05:30"),
            author=ROBIN,
            subject="move",
            trailers=(("Task", "one"), ("Task", "two")),
            paths=("moved.md", "seed.md"),
        )
    ]


def test_log_range_includes_both_merge_parents_before_the_merge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    base = git.head(repo, ambient=dict(os.environ))
    _git(repo, "checkout", "-qb", "side")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2022-01-01T00:00:00+00:00")
    _git(repo, "commit", "--allow-empty", "-qm", "side parent")
    parent = git.head(repo, ambient=dict(os.environ))
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2021-01-01T00:00:00+00:00")
    _git(repo, "commit", "--allow-empty", "-qm", "side child")
    child = git.head(repo, ambient=dict(os.environ))
    _git(repo, "checkout", "-q", "main")
    _git(repo, "commit", "--allow-empty", "-qm", "main child")
    main = git.head(repo, ambient=dict(os.environ))
    _git(repo, "merge", "--no-ff", "-qm", "merge side", "side")
    tip = git.head(repo, ambient=dict(os.environ))

    found = git.log_range(repo, base, tip, ambient=dict(os.environ))
    shas = [commit.sha for commit in found]

    assert len(shas) == 4
    assert set(shas) == {parent, child, main, tip}
    assert shas.index(parent) < shas.index(child) < shas.index(tip)
    assert shas.index(main) < shas.index(tip)
    assert found[-1].subject == "merge side"
    assert {commit.sha for commit in git.log_range(repo, main, tip, ambient=dict(os.environ))} == {parent, child, tip}


@pytest.mark.parametrize(("base", "tip"), [("missing", "HEAD"), ("HEAD", "missing"), ("missing", "missing")])
def test_log_range_raises_for_bad_revisions(tmp_path: Path, base: str, tip: str) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    with pytest.raises(GitError):
        git.log_range(repo, base, tip, ambient=dict(os.environ))


def test_log_range_on_an_unborn_repo_raises(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    with pytest.raises(GitError):
        git.log_range(repo, "HEAD", "HEAD", ambient=dict(os.environ))


@pytest.mark.parametrize(("base", "tip"), [("--all", "HEAD"), ("HEAD", "--all"), ("", "HEAD"), ("HEAD", "")])
def test_log_range_rejects_invalid_endpoints(tmp_path: Path, base: str, tip: str) -> None:
    with pytest.raises(ValueError, match=r"revision must not start with '-'|range endpoints must not be empty"):
        git.log_range(tmp_path, base, tip, ambient=dict(os.environ))


def test_show_at_reads_a_past_version_or_none(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    first = git.head(repo, ambient=dict(os.environ))
    (repo / "seed.md").write_text("second\n", encoding="utf-8")
    git.commit_paths(repo, ["seed.md"], "edit", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert git.show_at(repo, "seed.md", first, ambient=dict(os.environ)) == "seed\n"
    assert git.show_at(repo, "never.md", first, ambient=dict(os.environ)) is None


def _with_remote(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    repo = _init(tmp_path / "repo")
    _seed(repo)
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    return repo, remote


def test_push_sends_new_commits_and_upstream_names_the_branch(tmp_path: Path) -> None:
    repo, remote = _with_remote(tmp_path)
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    sha = git.commit_paths(repo, ["a.md"], "a", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert git.upstream(repo, ambient=dict(os.environ)) == "origin/main"
    git.push(repo, ambient=dict(os.environ))

    assert _git(remote, "rev-parse", "main").strip() == sha


def test_push_to_an_explicit_refspec(tmp_path: Path) -> None:
    repo, remote = _with_remote(tmp_path)
    git.push(repo, "origin", "HEAD:refs/heads/a2kay/diverged/box/20260929-1200", ambient=dict(os.environ))
    assert _git(remote, "rev-parse", "a2kay/diverged/box/20260929-1200").strip() == git.head(repo, ambient=dict(os.environ))


def test_fetch_then_is_ancestor_detects_divergence(tmp_path: Path) -> None:
    repo, remote = _with_remote(tmp_path)
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    (other / "b.md").write_text("b\n", encoding="utf-8")
    _git(other, "add", "b.md")
    _git(other, "-c", "user.name=O", "-c", "user.email=o@example.com", "commit", "-qm", "elsewhere")
    _git(other, "push", "-q")
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    git.commit_paths(repo, ["a.md"], "here", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    git.fetch(repo, ambient=dict(os.environ))

    assert git.is_ancestor(repo, "origin/main", "HEAD", ambient=dict(os.environ)) is False
    with pytest.raises(RemoteError) as info:
        git.push(repo, ambient=dict(os.environ))
    assert info.value.reason == "rejected"


def test_is_ancestor_true_for_a_fast_forward(tmp_path: Path) -> None:
    repo, _ = _with_remote(tmp_path)
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    git.commit_paths(repo, ["a.md"], "a", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    assert git.is_ancestor(repo, "origin/main", "HEAD", ambient=dict(os.environ)) is True


@pytest.mark.parametrize("revision", ["--root", "--abort", "--all", "--independent", "-x"])
def test_legacy_revision_helpers_reject_options_before_invoking_git(tmp_path: Path, revision: str) -> None:
    with pytest.raises(ValueError, match="revision must not start"):
        git.is_ancestor(tmp_path, revision, "HEAD", ambient=dict(os.environ))
    with pytest.raises(ValueError, match="revision must not start"):
        git.is_ancestor(tmp_path, "HEAD", revision, ambient=dict(os.environ))
    with pytest.raises(ValueError, match="revision must not start"):
        git.show_at(tmp_path, "seed.md", revision, ambient=dict(os.environ))
    with pytest.raises(ValueError, match="revision must not start"):
        git.merge(tmp_path, revision, author=ROBIN, committer=BOT, ambient=dict(os.environ))


def test_push_to_a_missing_remote_is_offline(tmp_path: Path) -> None:
    repo, remote = _with_remote(tmp_path)
    remote.rename(tmp_path / "gone.git")
    with pytest.raises(RemoteError) as info:
        git.push(repo, ambient=dict(os.environ))
    assert info.value.reason in {"offline", "auth"}
    assert info.value.retryable is (info.value.reason == "offline")


def test_classify_remote_failure_reads_git_stderr() -> None:
    assert git.classify_remote_failure("fatal: Authentication failed for 'https://x'") == "auth"
    assert git.classify_remote_failure("git@github.com: Permission denied (publickey).") == "auth"
    assert git.classify_remote_failure("fatal: could not read Username for 'https://github.com'") == "auth"
    assert git.classify_remote_failure("! [rejected]        main -> main (fetch first)") == "rejected"
    assert git.classify_remote_failure("! [rejected] main -> main (non-fast-forward)") == "rejected"
    assert git.classify_remote_failure("fatal: unable to access 'https://x/': Could not resolve host: x") == "offline"
    assert git.classify_remote_failure("ssh: connect to host x port 22: Network is unreachable") == "offline"
    assert git.classify_remote_failure("something else entirely") == "other"


def test_classify_remote_failure_ignores_status_digits_inside_urls() -> None:
    for text in (
        "fatal: unable to access http://127.0.0.1:59401/remote.git/: Failed to connect",
        "fatal: unable to access 'http://h:40301/x.git/': Failed to connect to h port 40301",
        "fatal: unable to access 'https://h/repo-403.git/': Could not resolve host: h",
        "fatal: unable to access 'https://h/a/401/b.git/': Connection timed out after 4010 ms",
    ):
        assert git.classify_remote_failure(text) == "offline", text


def test_classify_remote_failure_reads_real_http_statuses() -> None:
    assert git.classify_remote_failure("fatal: unable to access 'https://h/x.git/': The requested URL returned error: 403") == "auth"
    assert git.classify_remote_failure("fatal: unable to access 'https://h/x.git/': The requested URL returned error: 401") == "auth"
    assert git.classify_remote_failure("error: RPC failed; HTTP 403 curl 22 The requested URL returned error: 403") == "auth"
    assert git.classify_remote_failure("fatal: HTTP/1.1 401 Unauthorized") == "auth"


def test_upstream_is_none_without_tracking(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    assert git.upstream(repo, ambient=dict(os.environ)) is None


def test_commit_paths_stages_a_moved_directory_by_its_old_and_new_path(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / "Projects" / "p1" / "attachments").mkdir(parents=True)
    (repo / "Projects" / "p1" / "README.md").write_text("p1\n" * 10, encoding="utf-8")
    (repo / "Projects" / "p1" / "attachments" / "a.txt").write_text("att\n" * 10, encoding="utf-8")
    git.commit_paths(repo, ["Projects/p1"], "add", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    (repo / "Archive").mkdir()
    (repo / "Projects" / "p1").rename(repo / "Archive" / "p1")

    sha = git.commit_paths(repo, ["Projects/p1", "Archive/p1"], "move", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert sha is not None
    assert git.dirty_rels(repo, ambient=dict(os.environ)) == []
    assert sorted(_git(repo, "ls-files").split()) == ["Archive/p1/README.md", "Archive/p1/attachments/a.txt", "seed.md"]


def test_commit_paths_skips_an_ignored_path_it_was_handed(tmp_path: Path) -> None:
    repo = _init(tmp_path / "repo")
    _seed(repo)
    (repo / ".gitignore").write_text("*.distilled.md\n", encoding="utf-8")
    (repo / "a.md").write_text("a\n", encoding="utf-8")
    (repo / "a.distilled.md").write_text("derived\n", encoding="utf-8")

    sha = git.commit_paths(repo, ["a.md", "a.distilled.md"], "write", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert sha is not None
    assert _git(repo, "show", "--name-only", "--format=", sha).split() == ["a.md"]
    assert git.commit_paths(repo, ["a.distilled.md"], "write", author=ROBIN, committer=BOT, ambient=dict(os.environ)) is None


def _pair(tmp_path: Path) -> tuple[Path, Path]:
    remote = tmp_path / "remote.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    repo = _init(tmp_path / "repo")
    _seed(repo)
    _git(repo, "remote", "add", "origin", str(remote))
    _git(repo, "push", "-q", "-u", "origin", "main")
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(remote), str(other))
    return repo, other


def _write_commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", f"write {name}")


def _publish(other: Path, name: str, text: str) -> None:
    _write_commit(other, name, text)
    _git(other, "push", "-q")


def _parents(repo: Path) -> list[str]:
    return _git(repo, "show", "-s", "--format=%P", "HEAD").split()


def test_merge_of_an_ancestor_is_up_to_date(tmp_path: Path) -> None:
    repo, _ = _pair(tmp_path)
    _write_commit(repo, "a.md", "a\n")
    git.fetch(repo, ambient=dict(os.environ))
    result = git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    assert result.state == "up_to_date"
    assert result.changed == ()


def test_merge_fast_forwards_when_only_the_remote_moved(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "b.md", "b\n")
    git.fetch(repo, ambient=dict(os.environ))

    result = git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert result.state == "fast_forward"
    assert result.changed == ("b.md",)
    assert (repo / "b.md").read_text(encoding="utf-8") == "b\n"
    assert len(_parents(repo)) == 1


def test_merge_of_disjoint_work_makes_a_merge_commit_with_identity_and_trailers(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "b.md", "b\n")
    _write_commit(repo, "a.md", "a\n")
    git.fetch(repo, ambient=dict(os.environ))

    result = git.merge(
        repo, "origin/main", author=ROBIN, committer=BOT, message="sync", trailers=[("X-Why", "test")], ambient=dict(os.environ)
    )

    assert result.state == "merged"
    assert result.changed == ("b.md",)
    assert len(_parents(repo)) == 2
    assert _git(repo, "show", "-s", "--format=%an|%cn|%s", "HEAD").strip() == "Robin Vale|a2kay|sync"
    assert "X-Why: test" in _git(repo, "show", "-s", "--format=%B", "HEAD")
    assert _git(repo, "status", "--porcelain") == ""


def test_merge_that_conflicts_leaves_markers_with_the_base_and_names_the_paths(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "seed.md", "theirs\n")
    _write_commit(repo, "seed.md", "ours\n")
    git.fetch(repo, ambient=dict(os.environ))

    result = git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert result.state == "conflict"
    assert result.conflicted == ("seed.md",)
    assert git.merge_in_progress(repo)
    text = (repo / "seed.md").read_text(encoding="utf-8")
    assert "<<<<<<<" in text
    assert "|||||||" in text
    assert git.has_conflict_markers(repo / "seed.md")


def test_merge_blocked_by_a_local_edit_changes_nothing(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "seed.md", "theirs\n")
    (repo / "seed.md").write_text("uncommitted\n", encoding="utf-8")
    git.fetch(repo, ambient=dict(os.environ))

    result = git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    assert result.state == "blocked"
    assert result.error
    assert not git.merge_in_progress(repo)
    assert (repo / "seed.md").read_text(encoding="utf-8") == "uncommitted\n"


def test_merge_skips_hooks(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "b.md", "b\n")
    _write_commit(repo, "a.md", "a\n")
    for hook in ("pre-merge-commit", "commit-msg"):
        path = repo / ".git" / "hooks" / hook
        path.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        path.chmod(0o755)
    git.fetch(repo, ambient=dict(os.environ))

    assert git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ)).state == "merged"


def test_finish_merge_waits_until_the_markers_are_gone_then_commits(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "seed.md", "theirs\n")
    _publish(other, "b.md", "b\n")
    _write_commit(repo, "seed.md", "ours\n")
    git.fetch(repo, ambient=dict(os.environ))
    git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))

    early = git.finish_merge(repo, ["seed.md"], author=ROBIN, committer=BOT, message="sync", ambient=dict(os.environ))
    assert early.state == "conflict"
    assert early.conflicted == ("seed.md",)

    (repo / "seed.md").write_text("ours and theirs\n", encoding="utf-8")
    done = git.finish_merge(repo, ["seed.md"], author=ROBIN, committer=BOT, message="sync", ambient=dict(os.environ))

    assert done.state == "merged"
    assert sorted(done.changed) == ["b.md", "seed.md"]
    assert not git.merge_in_progress(repo)
    assert len(_parents(repo)) == 2
    assert _git(repo, "status", "--porcelain") == ""


def test_finish_merge_accepts_a_file_deleted_to_resolve_it(tmp_path: Path) -> None:
    repo, other = _pair(tmp_path)
    _publish(other, "seed.md", "theirs\n")
    _write_commit(repo, "seed.md", "ours\n")
    git.fetch(repo, ambient=dict(os.environ))
    git.merge(repo, "origin/main", author=ROBIN, committer=BOT, ambient=dict(os.environ))
    (repo / "seed.md").unlink()

    assert git.finish_merge(repo, ["seed.md"], author=ROBIN, committer=BOT, ambient=dict(os.environ)).state == "merged"
    assert "seed.md" not in _git(repo, "ls-files")


def test_finish_merge_without_a_merge_in_progress_is_up_to_date(tmp_path: Path) -> None:
    repo, _ = _pair(tmp_path)
    assert git.finish_merge(repo, [], author=ROBIN, committer=BOT, ambient=dict(os.environ)).state == "up_to_date"


def _operation(repo: Path) -> str | None:
    return git.operation_in_progress(repo, ambient=dict(os.environ))


def _try_git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=False, capture_output=True, env=dict(os.environ))


def _diverged(repo: Path) -> str:
    _git(repo, "checkout", "-q", "-b", "side")
    _write_commit(repo, "seed.md", "side\n")
    tip = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "checkout", "-q", "main")
    _write_commit(repo, "seed.md", "main\n")
    return tip


def test_a_clean_checkout_and_a_non_repo_have_no_operation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    repo = _init(tmp_path / "r")
    _seed(repo)
    assert _operation(repo) is None
    assert _operation(tmp_path) is None


@pytest.mark.parametrize("where", ["main", "linked"])
@pytest.mark.parametrize("command", ["merge", "cherry-pick", "revert", "rebase"])
def test_each_paused_operation_is_named(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str, command: str) -> None:
    apply_hermetic_env(monkeypatch)
    repo = _init(tmp_path / "r")
    _seed(repo)
    side = _diverged(repo)
    checkout = repo
    if where == "linked":
        checkout = tmp_path / "wt"
        _git(repo, "worktree", "add", "-q", "-b", "wt-branch", str(checkout), "main")
    if command == "merge":
        _try_git(checkout, "merge", "--no-edit", side)
    elif command == "cherry-pick":
        _try_git(checkout, "cherry-pick", side)
    elif command == "revert":
        _try_git(checkout, "revert", "--no-edit", "HEAD~1")
    else:
        _git(checkout, "checkout", "-q", "-B", "topic", side)
        _try_git(checkout, "rebase", "main")
    assert _operation(checkout) == command
    if where == "linked":
        assert _operation(repo) is None


def test_a_paused_multi_commit_pick_is_named_and_abort_clears_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    repo = _init(tmp_path / "r")
    _seed(repo)
    _write_commit(repo, "seed.md", "main\n")
    _git(repo, "checkout", "-q", "-b", "side", "HEAD~1")
    _write_commit(repo, "seed.md", "one\n")
    _write_commit(repo, "other.md", "two\n")
    _git(repo, "checkout", "-q", "main")
    _try_git(repo, "cherry-pick", "side~1", "side")
    assert _operation(repo) in {"cherry-pick", "sequencer"}
    _git(repo, "cherry-pick", "--abort")
    assert _operation(repo) is None


def test_abort_clears_the_operation_in_a_linked_worktree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    apply_hermetic_env(monkeypatch)
    repo = _init(tmp_path / "r")
    _seed(repo)
    side = _diverged(repo)
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", "-b", "wt-branch", str(wt), "main")
    _try_git(wt, "merge", "--no-edit", side)
    assert _operation(wt) == "merge"
    _git(wt, "merge", "--abort")
    assert _operation(wt) is None
