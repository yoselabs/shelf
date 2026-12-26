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
    return Path(env.get("TMPDIR") or tempfile.gettempdir()) / f"pytest-of-{getpass.getuser()}"


def count_files(base: Path, limit: int) -> int:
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
            continue
    return total


def advice(env: Mapping[str, str]) -> str | None:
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
    if _STACK not in ctx.profile.stacks:
        return not_applicable("no python-uv stack, so no pytest here")
    message = advice(ctx.env)
    if message is None:
        return passing("the pytest temp base is small or absent")
    base = base_of(ctx.env)
    return failing(message.split("; clear it")[0], f"rm -rf {base}", FixedBy.OWNER)
