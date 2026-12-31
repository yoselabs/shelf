from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

import content_digest

if TYPE_CHECKING:
    from collections.abc import Sequence

    from any_slot.git import Git

__all__ = ["NAME_PREFIX", "Tree", "ignore_state", "slot_names"]

NAME_PREFIX: Final = "slot-"
_MIN_ENTRY: Final = 4


def ignore_state(git: Git, repo: Path) -> None:
    exclude = Path(git.out(repo, "rev-parse", "--git-path", "info/exclude").strip())
    exclude = exclude if exclude.is_absolute() else repo / exclude
    exclude.parent.mkdir(parents=True, exist_ok=True)
    current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".yose/" not in current.splitlines():
        separator = "" if current.endswith("\n") or not current else "\n"
        exclude.write_text(f"{current}{separator}.yose/\n", encoding="utf-8")


def slot_names(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(
        (
            entry.name
            for entry in root.iterdir()
            if entry.is_dir() and entry.name.startswith(NAME_PREFIX) and entry.name.removeprefix(NAME_PREFIX).isdigit()
        ),
        key=lambda name: int(name.removeprefix(NAME_PREFIX)),
    )


class Tree:
    def __init__(self, git: Git, inputs: Sequence[str]) -> None:
        self._git = git
        self._inputs = tuple(inputs)

    def clean(self, path: Path) -> None:
        self._git.run(path, "reset", "-q", "--hard")
        self._git.run(path, "clean", "-fdq")

    def clean_nested(self, path: Path) -> None:
        self._git.run(path, "reset", "-q", "--hard")
        self._git.run(path, "clean", "-ffdq")

    def files(self, path: Path) -> tuple[str, ...]:
        raw = self._git.out(path, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0")
        found: list[str] = []
        skip = False
        for entry in raw:
            if skip:
                skip = False
                continue
            if len(entry) < _MIN_ENTRY:
                continue
            found.append(entry[3:])
            skip = entry[0] in "RC"
        return tuple(found)

    def digest(self, path: Path) -> str:
        parts = [
            (str(hit.relative_to(path)), content_digest.digest_file(hit))
            for pattern in self._inputs
            for hit in sorted(path.glob(pattern))
            if hit.is_file()
        ]
        return content_digest.digest(parts)
