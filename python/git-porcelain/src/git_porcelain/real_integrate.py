from __future__ import annotations

from typing import TYPE_CHECKING

from git_porcelain.porcelain import run_git, run_git_result
from git_porcelain.revision_validation import validate_revisions

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from git_porcelain.api import CommandResult


def merge_ff(repo: Path, ref: str, *, ambient: Mapping[str, str]) -> None:
    validate_revisions(ref)
    run_git(repo, "merge", "--ff-only", "--", ref, ambient=ambient, env={"LC_ALL": "C", "LANG": "C"})


def pull_rebase(repo: Path, remote: str, branch: str, *, ambient: Mapping[str, str]) -> CommandResult:
    return run_git_result(repo, "pull", "--rebase", "--", remote, branch, ambient=ambient)
