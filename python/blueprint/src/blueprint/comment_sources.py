from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from blueprint import code_files, comment_directives, config, docstring_consumption, floor, schema_types

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from blueprint.schema_types import Place

_TIMEOUT = 600.0
_RENDERED = ".config/blueprint/"


def _listed(repo: Path) -> list[str]:
    done = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=_TIMEOUT,
    )
    if done.returncode:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return sorted({n for n in done.stdout.decode(errors="surrogateescape").split("\0") if n})


def _file_language(repo: Path, rel: str) -> str | None:
    path = repo / rel
    if not path.is_file() or path.is_symlink():
        return None
    suffix = PurePosixPath(rel).suffix.lower()
    if suffix:
        return comment_directives.RULES.suffixes.get(suffix)
    with path.open("rb") as handle:
        first = handle.readline(200)
    return next((language for pattern, language in comment_directives.RULES.shebangs if pattern.match(first)), None)


def _generated(repo: Path) -> tuple[str, ...]:
    if not config.manifest(repo).is_file():
        return ()
    return tuple(o.rstrip("/") for g in config.tool(repo)[0].gate.generated for o in g.outputs)


def code(repo: Path, files: Sequence[str] | None = None) -> dict[str, str]:
    made = (*_generated(repo), *code_files.built(repo))
    skipped = floor.fixtures(repo)
    out: dict[str, str] = {}
    for rel in _listed(repo) if files is None else files:
        if rel.startswith(_RENDERED) or floor.under(rel, made) or floor.under(rel, skipped):
            continue
        language = _file_language(repo, rel)
        if language is not None:
            out[rel] = language
    return out


def python_sources(repo: Path) -> dict[str, bytes]:
    return {rel: (repo / rel).read_bytes() for rel, language in code(repo).items() if language == code_files.PYTHON}


@dataclass(frozen=True)
class Analysis:
    sources: Mapping[str, bytes]
    read: docstring_consumption.Consumption
    published: frozenset[Place]
    held: frozenset[Place]
    unread: frozenset[str]

    @property
    def protected(self) -> docstring_consumption.Consumption:
        return replace(self.read, consumed=self.read.consumed | self.held)


def analyze(
    sources: Mapping[str, bytes],
    *,
    schemas: Callable[[Mapping[str, bytes]], tuple[frozenset[Place], frozenset[Place], frozenset[str]]] = schema_types.docstrings_of,
) -> Analysis:
    published, held, unread = schemas(sources)
    return Analysis(dict(sources), docstring_consumption.analyze(sources, published=published), published, held, unread)


class Reader:
    def __init__(self, load: Callable[[], Mapping[str, bytes]], *, analyze: Callable[[Mapping[str, bytes]], Analysis] = analyze) -> None:
        self.load = load
        self.analyze = analyze
        self.analysis: Analysis | None = None

    def get(self, sources: Mapping[str, bytes] | None = None) -> Analysis:
        if self.analysis is None or (sources is not None and sources != self.analysis.sources):
            self.analysis = self.analyze(self.load() if sources is None else sources)
        return self.analysis


def consumption(repo: Path) -> docstring_consumption.Consumption:
    return analyze(python_sources(repo)).protected
