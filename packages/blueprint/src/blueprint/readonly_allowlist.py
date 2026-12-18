"""The global read-only command allowlist, rendered into `permissions.allow` (shelf-nbmm.107).

One base list, read verbs only; a repo extends it through `[settings] allow` in its blueprint.toml. The base is code in
blueprint's own folder, so a worker cannot edit it from the repo it works in.
"""

from __future__ import annotations

from typing import Final

BASE: Final[tuple[str, ...]] = (
    "Bash(git status:*)",
    "Bash(git log:*)",
    "Bash(git diff:*)",
    "Bash(git show:*)",
    "Bash(ls:*)",
    "Bash(cat:*)",
    "Bash(rg:*)",
    "Bash(bd list:*)",
    "Bash(bd show:*)",
    "Bash(bd ready:*)",
    "Bash(just --list:*)",
)


def render_allow(additions: tuple[str, ...]) -> list[str]:
    """The base, then the repo's additions in order, each rule once."""
    return list(dict.fromkeys((*BASE, *additions)))


def render_permissions(additions: tuple[str, ...]) -> dict[str, dict[str, list[str]]]:
    """The `permissions` block of an agent settings file."""
    return {"permissions": {"allow": render_allow(additions)}}
