from __future__ import annotations

import ast
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING

from any_arch.workspace import members

if TYPE_CHECKING:
    from pathlib import Path


class Corpus:
    def __init__(self) -> None:
        self.files: tuple[Source, ...] = ()


@dataclass(frozen=True)
class Source:
    rel: str
    package: str
    text: str
    tree: ast.Module
    corpus: Corpus = field(default_factory=Corpus, repr=False, compare=False)


@cache
def _parse(path: Path, mtime_ns: int, size: int) -> tuple[str, ast.Module]:
    del mtime_ns, size
    text = path.read_text(encoding="utf-8")
    return text, ast.parse(text)


def sources(root: Path, scope: tuple[str, ...]) -> list[Source]:
    directories = members(root)
    owners = {directory: (index, name) for index, (name, directory) in enumerate(directories.items())}
    patterns = [
        expanded
        for pattern in scope
        for expanded in (
            [pattern.replace("{member}", directory.relative_to(root).as_posix()) for directory in directories.values()]
            if "{member}" in pattern
            else [pattern]
        )
    ]
    paths = sorted({path for pattern in patterns for path in root.glob(pattern) if path.is_file()})
    corpus = Corpus()
    found: list[Source] = []
    for path in paths:
        stat = path.stat()
        text, tree = _parse(path, stat.st_mtime_ns, stat.st_size)
        rel = path.relative_to(root)
        package = min((owners[parent] for parent in path.parents if parent in owners), default=(len(owners), ""))[1]
        found.append(Source(rel.as_posix(), package, text, tree, corpus))
    corpus.files = tuple(found)
    return found
