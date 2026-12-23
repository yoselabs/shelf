"""The throwaway clone an audit judges its audit-only rows in, so the live checkout is never the thing that runs them.

A one-commit copy of the working tree (`snapshot`, the same one `gate.clean-clone` uses to tell "commit to verify" from a real
failure) in a temp dir, deleted afterwards: it holds uncommitted work too, so the audit judges what the owner has.
"""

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

# The audit-only rows that stay on the live checkout, each with why. A clone is a copy of the working tree: it has none of this
# checkout's .git (config, hooks, remotes, worktrees), none of bd's database (gitignored, so not copied), and it is not the
# machine. Every one of these only reads; `test_audit_throwaway_clone` runs them for real and compares the bytes of the whole tree.
# A row that moves to the clone leaves this table; a new audit-only row of gate/backlog/agents must be named here (a test says so).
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
    """Whether an audit judges `chk` in the throwaway clone: an audit-only row not named in LIVE_ROWS."""
    return chk.audit_only and chk.id not in LIVE_ROWS


def clone_head(ctx: Context, dest: Path) -> subprocess.CompletedProcess[str] | None:
    """`git clone` of the repo's HEAD into the empty `dest`; None when git is missing or timed out."""
    # GIT_LFS_SKIP_SMUDGE: a git-lfs on PATH that fails (a mise shim in an untrusted checkout) must not fail the clone itself.
    # core.hooksPath: a clone has no hooks of its own, and a global post-checkout that fails fails `git clone` itself.
    return ctx.run_fresh(
        "git",
        "-c",
        f"core.hooksPath={os.devnull}",
        "clone",
        "--quiet",
        str(ctx.repo),
        str(dest),
        timeout=300,
        env={**ctx.env, "GIT_LFS_SKIP_SMUDGE": "1"},
    )


def snapshot(ctx: Context, folder: Path) -> bool:
    """A one-commit repo of the working tree as it is: tracked and untracked files git does not ignore, symlinks kept as symlinks."""
    listed = ctx.listing()
    if listed is None:
        return False
    for rel in listed.visible:
        source = ctx.path(rel)
        if source.is_symlink() or source.is_file():
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target, follow_symlinks=False)  # a followed link to a folder is not a file and would be dropped
    # A throwaway commit: the machine's signing key (commit.gpgsign) or global hooks (core.hooksPath) must not stop it.
    quiet = ("-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", "-c", "user.email=blueprint@invalid")
    steps = (
        ("init", "-q"),
        ("add", "-A"),
        (*quiet, "-c", "user.name=blueprint", "commit", "--allow-empty", "-qm", "snapshot"),
    )
    return all((done := ctx.run("git", *args, cwd=folder, timeout=300)) is not None and done.returncode == 0 for args in steps)


@contextmanager
def throwaway(ctx: Context) -> Generator[Context | Finding]:
    """A context over a throwaway one-commit copy of the working tree, deleted on exit; a Finding (not checked) when it cannot be made."""
    with tempfile.TemporaryDirectory(prefix="blueprint-audit-") as tmp:
        if not snapshot(ctx, Path(tmp)):
            yield not_checked(
                "could not copy the working tree into the throwaway clone the audit-only rows run in",
                "make `git ls-files` and `git commit` work here",
            )
            return
        # A fresh memo: an answer cached about the live checkout is not an answer about the clone.
        yield replace(ctx, repo=Path(tmp).resolve(), memo={}, notices=[])


@contextmanager
def judging(
    ctx: Context, checks: list[Check], *, audit: bool, judge: Callable[[Check, Context], list[Sub]]
) -> Generator[Callable[[Check], list[Sub]]]:
    """How each check is judged: on the live checkout, or, in an audit, an audit-only row in a throwaway clone gone afterwards."""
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
