from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from content_digest import digest_text

from any_frontmatter.document import Document, FrontmatterError, read, write

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path


class StaleVersionError(FrontmatterError):
    def __init__(self, path: Path, expected: str, actual: str | None) -> None:
        super().__init__(f"version conflict on {path.name}")
        self.path = path
        self.expected = expected
        self.actual = actual


@dataclass(frozen=True)
class WriteOutcome:
    path: Path
    version: str


def canonicalize(doc: Document) -> str:
    return _canonical(doc.frontmatter, doc.body)


def version_of(frontmatter: Mapping[str, object], body: str) -> str:
    return digest_text(_canonical(frontmatter, body), length=64)


def compute_version(doc: Document) -> str:
    return version_of(doc.frontmatter, doc.body)


def version_of_file(path: Path) -> str:
    return compute_version(read(path))


def check_version(path: Path, expected: str) -> None:
    current = version_of_file(path)
    if current != expected:
        raise StaleVersionError(path, expected, current)


def write_checked(
    path: Path,
    *,
    merge: Callable[[Document], Document],
    expected: str | None = None,
    retries: int = 2,
) -> WriteOutcome:

    def current() -> tuple[Document, str | None]:
        if path.exists():
            doc = read(path)
            return doc, compute_version(doc)
        return Document(frontmatter={}, body=""), None

    base, base_version = current()
    if expected is None:
        new = merge(base)
        write(path, new)
        return WriteOutcome(path=path, version=compute_version(new))
    attempt = 0
    while base_version == expected:
        new = merge(base)
        write(path, new)
        version = compute_version(new)
        if version_of_file(path) == version:
            return WriteOutcome(path=path, version=version)
        attempt += 1
        if attempt > retries:
            break
        base, base_version = current()
    raise StaleVersionError(path, expected, base_version)


def _canonical(frontmatter: Mapping[str, object], body: str) -> str:
    fm = json.dumps(dict(frontmatter), sort_keys=True, ensure_ascii=False, default=str)
    normalized = body.replace("\r\n", "\n").replace("\r", "\n")
    return fm + "\n" + normalized.rstrip("\n") + "\n"
