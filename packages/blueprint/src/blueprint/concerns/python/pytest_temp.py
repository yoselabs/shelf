"""`stack.pytest-temp-base`: a pytest temp base holding many files slows every pytest session start.

pytest prunes `pytest-of-<user>` under the system temp dir at session start, and the prune walks every file. On 2026-12-01 195k files
(800 MB) made that walk ~22 s: it showed as a flaky time-budget failure in a test that takes 0.5 s alone (shelf-d4qu).
A row, not a gate step: it reads this machine's temp dir, not the repo, so it is audit-only (like `stack.python-installed`), and the
shelf's time-budget plugin names the same fact when a test goes over budget, which is the moment it matters.
Threshold 20,000 files: ~2 s of prune at the measured ~0.1 ms a file, a tenth of the 20 s test budget.
`BLUEPRINT_PYTEST_TEMP_FILES` overrides.
"""

from __future__ import annotations

import getpass
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint.model import FixedBy, check, failing, not_applicable, passing

if TYPE_CHECKING:
    from collections.abc import Mapping

    from blueprint.model import Context, Finding

_STACK = "python-uv"
THRESHOLD = 20_000


def base_of(env: Mapping[str, str]) -> Path:
    """`pytest-of-<user>` under the temp dir `env` names (TMPDIR, else the system's)."""
    return Path(env.get("TMPDIR") or tempfile.gettempdir()) / f"pytest-of-{getpass.getuser()}"


def count_files(base: Path, limit: int) -> int:
    """Files under `base`, counting stops one past `limit`: the walk of a huge tree is the cost being reported.

    Every pytest session on the machine shares this base and prunes it at start, so a directory can vanish mid-walk: it counts as empty.
    """
    total = 0
    pending = [base]
    while pending and total <= limit:
        try:
            with os.scandir(pending.pop()) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    if entry.is_dir(follow_symlinks=False):
                        pending.append(Path(entry.path))
                    else:
                        total += 1
        except FileNotFoundError:
            continue  # another session's pytest pruned this directory mid-walk: it holds no files now
    return total


def advice(env: Mapping[str, str]) -> str | None:
    """A sentence naming the temp base and the command to clear it, or None when it is small or absent."""
    limit = int(env.get("BLUEPRINT_PYTEST_TEMP_FILES") or THRESHOLD)
    base = base_of(env)
    if not base.is_dir():
        return None
    if count_files(base, limit) <= limit:
        return None
    return f"the pytest temp base {base} holds over {limit} files; clear it: rm -rf {base}"


@check(
    "stack.pytest-temp-base",
    "the pytest temp base on this machine holds few files (pytest prunes it at every session start)",
    audit_only=True,
    layer="stack",
)
def pytest_temp_base(ctx: Context) -> Finding:
    """Count the files under `pytest-of-<user>`; over the threshold, a slow session start waits to be mistaken for a flaky test."""
    if _STACK not in ctx.profile.stacks:
        return not_applicable("no python-uv stack, so no pytest here")
    message = advice(ctx.env)
    if message is None:
        return passing("the pytest temp base is small or absent")
    base = base_of(ctx.env)
    return failing(message.split("; clear it")[0], f"rm -rf {base}", FixedBy.OWNER)
