from __future__ import annotations

from typing import TYPE_CHECKING, Unpack

from git_porcelain.api_results import Sha
from git_porcelain.history import _identity_env
from git_porcelain.real import RealRepo
from git_porcelain.real_push_refs import send

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from git_porcelain.operation_options import EmptyCommitOptions, PushOptions
    from git_porcelain.push_refs_results import PushEdit, RefOutcome


def push_refs(repo: Path, remote: str, edits: Sequence[PushEdit], **options: Unpack[PushOptions]) -> tuple[RefOutcome, ...]:
    runner = RealRepo(repo, ambient=options["ambient"])
    return send(runner.worktree(repo), remote, edits, ["--atomic"], timeout=options.get("timeout", 120), config=options.get("config"))


def push_refs_partial(repo: Path, remote: str, edits: Sequence[PushEdit], **options: Unpack[PushOptions]) -> tuple[RefOutcome, ...]:
    runner = RealRepo(repo, ambient=options["ambient"])
    return send(runner.worktree(repo), remote, edits, ["--no-atomic"], timeout=options.get("timeout", 120), config=options.get("config"))


def empty_commit(repo: Path, message: str, **options: Unpack[EmptyCommitOptions]) -> Sha:
    runner = RealRepo(repo, ambient=options["ambient"], env=_identity_env(options["author"], options["committer"]))
    cfg = [arg for key, value in (options.get("config") or {}).items() for arg in ("-c", f"{key}={value}")]
    timeout = options.get("timeout", 120)
    tree = runner.run(repo, *cfg, "mktree", stdin="", timeout=timeout).out.strip()
    return Sha(runner.run(repo, *cfg, "commit-tree", "--no-gpg-sign", tree, stdin=message, timeout=timeout).out.strip())
