"""The tracker adapter: the one module that knows the tracker's command (`bd`) and its JSON."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

from task_spec.parse import parse_task

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from pathlib import Path

    from task_spec.model import Task


TIMEOUT_SECONDS = 120


def run_bd(args: Sequence[str], cwd: Path) -> str:
    """Run ``bd`` in ``cwd`` and return stdout; a failure raises with the tracker's own message."""
    done = subprocess.run(["bd", *args], cwd=cwd, capture_output=True, text=True, check=False, timeout=TIMEOUT_SECONDS)
    if done.returncode != 0:
        message = f"bd {' '.join(args)} failed in {cwd.name}: {done.stderr.strip() or done.stdout.strip()}"
        raise RuntimeError(message)
    return done.stdout


def fetch_one(runner: Callable[[Sequence[str], Path], str], task_id: str, cwd: Path) -> Task | None:
    rows = json.loads(runner(["show", task_id, "--json"], cwd))
    return parse_task(rows[0]) if rows else None


def fetch_live(runner: Callable[[Sequence[str], Path], str], cwd: Path) -> list[Task]:
    """Every task that is not closed."""
    return [parse_task(row) for row in json.loads(runner(["list", "--json", "--limit", "0"], cwd)) if row.get("status") != "closed"]


def fetch_ids(runner: Callable[[Sequence[str], Path], str], cwd: Path) -> set[str]:
    """Every task id, closed ones included."""
    return {str(row["id"]) for row in json.loads(runner(["list", "--json", "--limit", "0", "--all"], cwd))}


def discover_repos(workspaces: Path) -> list[Path]:
    """Main checkouts: a direct child holding ``.beads/embeddeddolt``. A worktree has only a redirect there, so it is skipped."""
    return sorted(p for p in workspaces.iterdir() if (p / ".beads" / "embeddeddolt").is_dir())


def find_repo(start: Path) -> Path:
    """The nearest ancestor of ``start`` with a ``.beads`` directory (a worktree counts), else ``start``."""
    for candidate in (start, *start.parents):
        if (candidate / ".beads").is_dir():
            return candidate
    return start
