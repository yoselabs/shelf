from __future__ import annotations

from pathlib import Path

_GITDIR = "gitdir:"


def repo_root(worktree: Path) -> Path:
    entry = worktree / ".git"
    if not entry.is_file():
        return worktree
    first = entry.read_text(encoding="utf-8").strip()
    if not first.startswith(_GITDIR):
        return worktree
    gitdir = Path(first.removeprefix(_GITDIR).strip())
    if not gitdir.is_absolute():
        gitdir = (worktree / gitdir).resolve()
    return gitdir.parent.parent.parent if gitdir.parent.name == "worktrees" else worktree
