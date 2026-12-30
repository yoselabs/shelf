from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence
    from pathlib import Path

_SELECTION_OPTIONS = ("-k", "-m", "--keyword", "--markexpr", "--deselect", "--ignore", "--ignore-glob")
_UNWALKED = frozenset({"node_modules", "__pycache__"})


def explicit_filter(extra: Sequence[str]) -> bool:
    return any(word.split("=", 1)[0] in _SELECTION_OPTIONS or word.startswith(("-k", "-m")) for word in extra)


def discover_test_files(folder: Path) -> list[Path]:
    return [
        file
        for file in sorted(folder.rglob("*.py"))
        if (file.name.startswith("test_") or file.name.endswith("_test.py"))
        and not any(part.startswith(".") or part in _UNWALKED for part in file.relative_to(folder).parts[:-1])
    ]


def empty_suites(paths: Sequence[str], cwd: Path, selected: Iterable[str]) -> tuple[str, ...]:
    files = {(cwd / nodeid.partition("::")[0]).resolve() for nodeid in selected}
    empty: list[str] = []
    for path in paths:
        target = (cwd / path.partition("::")[0]).resolve()
        if any(file == target or file.is_relative_to(target) for file in files):
            continue
        if target.is_file() or discover_test_files(target):
            empty.append(path)
    return tuple(empty)
