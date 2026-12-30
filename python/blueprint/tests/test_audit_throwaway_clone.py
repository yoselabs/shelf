from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.model import REGISTRY, Context, Finding, Profile, Verdict, check, passing
from blueprint.runner import run, run_audit

from blueprint import audit_clone, escape_scan

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.testing import Repo

_SEEN: list[Path] = []


@pytest.fixture
def probes() -> Iterator[None]:
    before = list(REGISTRY)
    _SEEN.clear()

    @check("scratch.in-clone", "an audit-only row", audit_only=True)
    def in_clone(ctx: Context) -> Finding:
        _SEEN.append(ctx.repo)
        (ctx.repo / "written-by-the-audit.txt").write_text("x", encoding="utf-8")
        return passing(f"judged in {ctx.repo.name}")

    @check("gate.scratch-live", "an audit-only row that reads this checkout's own git state", audit_only=True)
    def live(ctx: Context) -> Finding:
        _SEEN.append(ctx.repo)
        return passing("judged live")

    audit_clone.LIVE_ROWS["gate.scratch-live"] = "a probe that reads this checkout"
    yield
    del audit_clone.LIVE_ROWS["gate.scratch-live"]
    REGISTRY[:] = before


def _git_state(repo: Repo) -> dict[str, str]:
    env = {**repo.env, "GIT_OPTIONAL_LOCKS": "0"}

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo.root, env=env, check=True, capture_output=True, text=True).stdout

    dot_git = repo.root / ".git"
    files = {p.relative_to(dot_git).as_posix(): p.read_bytes() for p in sorted(dot_git.rglob("*")) if p.is_file()}
    return {
        "head": git("rev-parse", "HEAD"),
        "index": git("ls-files", "--stage"),
        "status": git("status", "--porcelain=v2", "--branch", "--untracked-files=all", "--ignored"),
        "refs": git("for-each-ref"),
        "untracked": git("ls-files", "--others", "--exclude-standard"),
        "stash": git("stash", "list"),
        "dot-git": repr(files),
    }


def _messy_checkout(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write("kept.txt", "one\n")
    repo.commit()
    repo.git("tag", "v1")
    repo.write("kept.txt", "two\n")
    repo.write("stashed.txt", "s\n")
    repo.git("stash", "push", "-u", "-m", "audit-test-stash")
    repo.write("staged.txt", "staged\n")
    repo.git("add", "staged.txt")
    repo.write("kept.txt", "dirty\n")
    repo.write("untracked.txt", "u\n")


def test_the_live_checkout_git_state_is_byte_identical_after_an_audit(repo: Repo, probes: None) -> None:
    _messy_checkout(repo)
    before = _git_state(repo)
    run_audit(repo.root, env=repo.env)
    assert _git_state(repo) == before


def test_an_audit_only_row_runs_in_a_clone_and_the_clone_is_deleted(repo: Repo, probes: None) -> None:
    _messy_checkout(repo)
    rows = {r.id: r for r in run_audit(repo.root, env=repo.env).rows}
    clone = _SEEN[0]
    assert clone != repo.root.resolve()
    assert not clone.exists()
    assert not (repo.root / "written-by-the-audit.txt").exists()
    assert rows["scratch.in-clone"].verdict is Verdict.PASSING


def test_a_row_reading_this_checkouts_git_state_runs_live(repo: Repo, probes: None) -> None:
    _messy_checkout(repo)
    run_audit(repo.root, env=repo.env)
    assert repo.root.resolve() in _SEEN


def test_the_per_commit_gate_makes_no_clone(repo: Repo, probes: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _messy_checkout(repo)

    def refuse(*_args: object, **_kwargs: object) -> None:
        message = "a clone was made"
        raise AssertionError(message)

    monkeypatch.setattr(audit_clone, "throwaway", refuse)
    run(repo.root, env=repo.env)


def test_the_clone_holds_the_working_tree_as_it_is_uncommitted_work_included(repo: Repo, probes: None) -> None:
    repo.write("untracked.txt", "u\n")
    seen: list[str] = []

    @check("scratch.sees-tree", "reads the tree it is judged in", audit_only=True)
    def sees_tree(ctx: Context) -> Finding:
        seen.append((ctx.repo / "untracked.txt").read_text(encoding="utf-8"))
        return passing("read")

    run_audit(repo.root, env=repo.env)
    assert seen == ["u\n"]


def test_audit_preserves_history_without_creating_a_commit(repo: Repo, probes: None) -> None:
    repo.write("removed.txt", "old\n")
    repo.commit()
    head = repo.git("rev-parse", "HEAD")
    commits = repo.git("rev-list", "--all")
    (repo.root / "removed.txt").unlink()
    repo.write("untracked.txt", "new\n")
    seen: list[tuple[str | None, str | None, str | None, bool]] = []

    @check("scratch.history", "preserves history and indexes working files without a commit", audit_only=True)
    def history(ctx: Context) -> Finding:
        seen.append(
            (
                ctx.git("rev-parse", "HEAD"),
                ctx.git("rev-list", "--all"),
                ctx.git("show", ":untracked.txt"),
                (ctx.repo / "removed.txt").exists(),
            )
        )
        return passing("read")

    run_audit(repo.root, env=repo.env)
    assert seen == [(head, commits, "new\n", False)]


def test_an_unborn_audit_indexes_files_without_inventing_head(repo: Repo, probes: None) -> None:
    repo.write("untracked.txt", "new\n")
    seen: list[tuple[str | None, str | None]] = []

    @check("scratch.unborn", "an unborn repository stays unborn", audit_only=True)
    def unborn(ctx: Context) -> Finding:
        seen.append((ctx.git("rev-parse", "--verify", "HEAD"), ctx.git("show", ":untracked.txt")))
        return passing("read")

    run_audit(repo.root, env=repo.env)
    assert seen == [(None, "new\n")]


def _tree_bytes(repo: Repo) -> dict[str, bytes]:
    return {p.relative_to(repo.root).as_posix(): p.read_bytes() for p in sorted(repo.root.rglob("*")) if p.is_file()}


def test_the_real_rows_leave_the_whole_checkout_byte_identical(repo: Repo) -> None:
    repo.write("justfile", "check:\n\ttrue\n")
    repo.write(".beads/config.yaml", "issue-prefix: t\n")
    repo.write(".gitattributes", "*.bin filter=lfs diff=lfs merge=lfs -text\n")
    repo.commit()
    repo.write("dirty.txt", "uncommitted\n")
    before = _tree_bytes(repo)
    rows = run_audit(repo.root, env=repo.env).rows
    assert {"gate.clean-clone", "backlog.lint", "gate.git-remote"} <= {r.id for r in rows}
    assert _tree_bytes(repo) == before


def test_every_audit_only_row_of_a_state_reading_concern_is_named_live() -> None:
    audit_only = {c.id: c for c in REGISTRY if c.audit_only}
    named = set(audit_clone.LIVE_ROWS)
    assert named <= set(audit_only), f"LIVE_ROWS names rows that do not exist or are not audit-only: {sorted(named - set(audit_only))}"
    unnamed = [i for i, c in audit_only.items() if c.concern in {"gate", "backlog", "agents"} and i not in named]
    assert not unnamed, f"audit-only rows that would run in the clone though they read this checkout: {unnamed}"


@pytest.mark.parametrize("checkout", ["main", "topic", "detached"])
@pytest.mark.parametrize("snapshot", [False, True])
@pytest.mark.parametrize("remote_head", [False, True])
def test_clones_preserve_the_sources_remote_bases(repo: Repo, tmp_path: Path, checkout: str, *, snapshot: bool, remote_head: bool) -> None:
    repo.write("base.txt", "old\n")
    repo.commit()
    stale = repo.git("rev-parse", "HEAD").strip()
    repo.write("base.txt", "remote-only\n")
    repo.commit()
    tip = repo.git("rev-parse", "HEAD").strip()
    repo.git("remote", "add", "origin", str(tmp_path / "unavailable.git"))
    repo.git("update-ref", "refs/remotes/origin/main", tip)
    repo.git("update-ref", "refs/remotes/origin/release", tip)
    if remote_head:
        repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/release")
    repo.git("checkout", "-b", "topic")
    repo.git("update-ref", "refs/heads/main", stale)
    source = repo.root
    if checkout == "main":
        repo.git("checkout", "main")
    elif checkout == "detached":
        source = tmp_path / "detached"
        repo.git("worktree", "add", "--detach", str(source), tip)
    repo.git("pack-refs", "--all")
    before = _git_state(repo)
    ctx = Context(source, Profile("library", (), (), (), None), env=repo.env)
    expected_refs = ctx.git("for-each-ref", "--format=%(refname) %(objectname) %(symref)", "refs/remotes/origin/")
    dest = tmp_path / "clone"
    if snapshot:
        assert audit_clone.snapshot(ctx, dest)
    else:
        done = audit_clone.clone_head(ctx, dest, checkout=True)
        assert done is not None
        assert done.returncode == 0
    cloned = Context(dest, ctx.profile, env=repo.env)
    assert cloned.git("for-each-ref", "--format=%(refname) %(objectname) %(symref)", "refs/remotes/origin/") == expected_refs
    assert cloned.git("rev-parse", "HEAD") == ctx.git("rev-parse", "HEAD")
    assert escape_scan.base_of(dest) == escape_scan.base_of(source)
    assert cloned.git("show", "origin/main:base.txt") == "remote-only\n"
    assert _git_state(repo) == before


@pytest.mark.parametrize("snapshot", [False, True])
def test_clones_without_origin_refs_keep_the_ordinary_clone_base(repo: Repo, tmp_path: Path, *, snapshot: bool) -> None:
    repo.write("base.txt", "local\n")
    repo.commit()
    before = _git_state(repo)
    ctx = Context(repo.root, Profile("library", (), (), (), None), env=repo.env)
    dest = tmp_path / "clone"
    if snapshot:
        assert audit_clone.snapshot(ctx, dest)
    else:
        done = audit_clone.clone_head(ctx, dest, checkout=True)
        assert done is not None
        assert done.returncode == 0
    cloned = Context(dest, ctx.profile, env=repo.env)
    assert cloned.git("rev-parse", "origin/main") == ctx.git("rev-parse", "HEAD")
    assert cloned.git("symbolic-ref", "refs/remotes/origin/HEAD") == "refs/remotes/origin/main\n"
    assert _git_state(repo) == before
