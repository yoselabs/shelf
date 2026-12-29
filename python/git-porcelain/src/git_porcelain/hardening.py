from __future__ import annotations

import os
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from git_porcelain.history import Identity

__all__ = ["HARDENED", "PUSH_REFUSED", "appended_config", "hardened_env", "push_barred_env"]

HARDENED: Final = (
    ("core.hooksPath", "/dev/null"),
    ("core.fsmonitor", "false"),
    ("commit.gpgSign", "false"),
    ("maintenance.auto", "false"),
)
PUSH_REFUSED: Final = "git-porcelain-push-refused://"


def appended_config(ambient: Mapping[str, str], entries: Sequence[tuple[str, str]]) -> dict[str, str]:
    count = ambient.get("GIT_CONFIG_COUNT") or "0"
    if not count.isascii() or not count.isdigit():
        msg = f"malformed GIT_CONFIG_COUNT: {count!r}"
        raise ValueError(msg)
    n = int(count)
    added = {"GIT_CONFIG_COUNT": str(n + len(entries))}
    for i, (key, value) in enumerate(entries, n):
        added |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
    return added


def hardened_env(ambient: Mapping[str, str], *, identity: Identity | None = None, ceiling: Path | None = None) -> dict[str, str]:
    env = appended_config(ambient, HARDENED)
    if identity is not None:
        env |= {
            "GIT_AUTHOR_NAME": identity.name,
            "GIT_AUTHOR_EMAIL": identity.email,
            "GIT_COMMITTER_NAME": identity.name,
            "GIT_COMMITTER_EMAIL": identity.email,
        }
    if ceiling is not None:
        kept = ambient.get("GIT_CEILING_DIRECTORIES")
        env["GIT_CEILING_DIRECTORIES"] = os.pathsep.join([str(ceiling), *([kept] if kept else [])])
    return env


def push_barred_env() -> dict[str, str]:
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{PUSH_REFUSED}.pushInsteadOf", "GIT_CONFIG_VALUE_0": ""}
