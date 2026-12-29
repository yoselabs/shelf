from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, get_args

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

type Network = Literal["off", "on"]


def credential_paths(home: Path) -> tuple[Path, ...]:
    return tuple(home / x for x in CREDENTIALS)


@dataclass(frozen=True)
class Box:
    writable: tuple[Path, ...]
    hidden: tuple[Path, ...] = ()
    frozen: tuple[Path, ...] = ()
    temp: bool = True
    reopened: tuple[Path, ...] = ()
    network: Network = "off"

    def __post_init__(self) -> None:
        if self.network not in get_args(Network.__value__):
            msg = f"a box's network is off or on, not {self.network!r}"
            raise ValueError(msg)
        for p in (*self.writable, *self.hidden, *self.frozen, *self.reopened):
            if not Path(p).is_absolute():
                msg = f"a box names absolute folders, not {str(p)!r}"
                raise ValueError(msg)
