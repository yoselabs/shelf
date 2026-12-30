from __future__ import annotations

import os
import shutil
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import Context, Finding, Sub, not_checked

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable, Generator

    from blueprint.model import Check

LIVE_ROWS: dict[str, str] = {
    "gate.hooks-installed": "reads this checkout's .git/hooks",
    "gate.default-branch": "reads this checkout's HEAD and refs",
    "gate.git-remote": "reads this checkout's remotes",
    "gate.git-config-clean": "reads this checkout's own .git/config",
    "gate.lfs-installed": "reads this checkout's git filter config",
    "gate.clean-clone": "makes its own throwaway clones (HEAD, and the tree for `commit to verify`): a copy of a copy adds nothing",
    "backlog.strict-config": "bd's effective config comes from the database this checkout holds",
    "backlog.hooks-installed": "reads this checkout's .git/hooks",
    "backlog.sync-remote": "bd's Dolt remotes live in the database this checkout holds",
    "backlog.lint": "bd's issues live in the database this checkout holds",
    "agents.other-worktrees": "lists this checkout's linked worktrees",
    "stack.tools-installed": "asks this machine's tools by name; a test that fakes a tool on PATH fakes it for the snapshot's own git too",
    "stack.python-installed": "asks this machine for its interpreters",
    "stack.python-uv.uv-tool": "asks this machine for its installed uv tools",
    "stack.pytest-temp-base": "walks this machine's temp dir",
}


def runs_in_clone(chk: Check) -> bool:
    return chk.audit_only and chk.id not in LIVE_ROWS


def clone_head(ctx: Context, dest: Path, *, checkout: bool) -> subprocess.CompletedProcess[str] | None:
    cloned = ctx.run_fresh(
        "git",
        "-c",
        f"core.hooksPath={os.devnull}",
        "clone",
        "--quiet",
        *(() if checkout else ("--no-checkout",)),
        str(ctx.repo),
        str(dest),
        timeout=300,
        env={**ctx.env, "GIT_LFS_SKIP_SMUDGE": "1"},
    )
    if cloned is None or cloned.returncode != 0:
        return cloned
    refs = ctx.run_fresh("git", "for-each-ref", "--format=%(refname) %(symref)", "refs/remotes/origin/")
    if refs is None or refs.returncode != 0:
        return refs
    if not refs.stdout:
        return cloned
    commands: list[tuple[str, ...]] = [
        ("update-ref", "--no-deref", "-d", "refs/remotes/origin/HEAD"),
        (
            "fetch",
            "--quiet",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            "--no-auto-maintenance",
            "--prune",
            str(ctx.repo),
            "+refs/remotes/origin/*:refs/remotes/origin/*",
        ),
    ]
    for line in refs.stdout.splitlines():
        ref, _, target = line.partition(" ")
        if target:
            commands.append(("symbolic-ref", ref, target))
    for argv in commands:
        done = ctx.run_fresh("git", "-c", f"core.hooksPath={os.devnull}", *argv, cwd=dest, timeout=300)
        if done is None or done.returncode != 0:
            return done
    return cloned


def snapshot(ctx: Context, folder: Path) -> bool:
    listed = ctx.listing()
    if listed is None:
        return False
    cloned = clone_head(ctx, folder, checkout=False)
    if cloned is None or cloned.returncode != 0:
        return False
    if ctx.git("rev-parse", "--verify", "HEAD") is not None:
        indexed = ctx.run("git", "read-tree", "HEAD", cwd=folder, timeout=300)
        if indexed is None or indexed.returncode != 0:
            return False
    for rel in listed.visible:
        source = ctx.path(rel)
        if source.is_symlink() or source.is_file():
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)
    added = ctx.run("git", "add", "-A", cwd=folder, timeout=300)
    return added is not None and added.returncode == 0


@contextmanager
def throwaway(ctx: Context) -> Generator[Context | Finding]:
    with tempfile.TemporaryDirectory(prefix="blueprint-audit-") as tmp:
        if not snapshot(ctx, Path(tmp)):
            yield not_checked(
                "could not copy the working tree into the throwaway clone the audit-only rows run in",
                "make `git ls-files`, `git clone` and `git add` work here",
            )
            return
        yield replace(ctx, repo=Path(tmp).resolve(), memo={}, notices=[])


@contextmanager
def judging(
    ctx: Context, checks: list[Check], *, audit: bool, judge: Callable[[Check, Context], list[Sub]]
) -> Generator[Callable[[Check], list[Sub]]]:
    if not (audit and any(runs_in_clone(c) for c in checks)):
        yield lambda chk: judge(chk, ctx)
        return
    with throwaway(ctx) as cloned:
        if isinstance(cloned, Context):
            yield lambda chk: judge(chk, cloned if runs_in_clone(chk) else ctx)
            ctx.notices.extend(cloned.notices)
            ctx.used_overrides |= cloned.used_overrides
            return
        refused = cloned
        yield lambda chk: [Sub(chk.concern, chk.id, chk.statement, refused)] if runs_in_clone(chk) else judge(chk, ctx)
