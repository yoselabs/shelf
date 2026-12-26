from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

CREDENTIALS = (
    ".ssh",
    ".aws",
    ".gnupg",
    ".azure",
    ".config/gh",
    ".docker",
    ".netrc",
    ".git-credentials",
    ".codex",
    ".grok",
    ".claude",
    ".claude.json",
    ".local/share/opencode",
    "Library/Keychains",
)


def credential_paths(home: Path) -> tuple[Path, ...]:
    return tuple(home / x for x in CREDENTIALS)


@dataclass(frozen=True)
class Box:
    writable: tuple[Path, ...]
    hidden: tuple[Path, ...] = ()
    frozen: tuple[Path, ...] = ()
    temp: bool = True
    reopened: tuple[Path, ...] = ()
    env_allow: tuple[str, ...] = ()
    env_extra: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for p in (*self.writable, *self.hidden, *self.frozen, *self.reopened):
            if not Path(p).is_absolute():
                msg = f"a box names absolute folders, not {str(p)!r}"
                raise ValueError(msg)
