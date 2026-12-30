from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest

from blueprint import code_files, comment_ban, comment_sources, docstring_consumption, findings, schema_types

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from blueprint.testing import Repo


def test_read_only_reports_share_one_analysis_and_keep_schema_and_reader_results(tmp_path: Path) -> None:
    sources = {
        "a.py": b'def used():\n    """Returns help."""\n    return 1\n',
        "reader.py": b"from a import used\nhelp(used)\n",
        "schema.py": b'from dataclasses import dataclass\n@dataclass\nclass Record:\n    """Record text."""\n    value: str\n',
        "unused.py": b'def unused():\n    """Returns prose."""\n    return 1\n',
    }
    calls: list[Mapping[str, bytes]] = []

    def analyze(data: Mapping[str, bytes]) -> comment_sources.Analysis:
        calls.append(data)
        return comment_sources.analyze(data)

    read = comment_sources.Reader(lambda: sources, analyze=analyze)
    done = subprocess.CompletedProcess(["ruff"], 1, stdout="", stderr="")
    for path, line, kept in (("a.py", 2, True), ("schema.py", 4, True), ("unused.py", 2, False)):
        rows = [("D401", path, line, "message")]
        found = findings.Report(tmp_path, tmp_path, read).read(findings.RUFF, done, lambda _out, rows=rows: rows)
        assert bool(found.lines) is not kept
    analysis = read.get()
    original = docstring_consumption.analyze(sources)
    published, held, unread = schema_types.docstrings_of(sources)
    assert analysis.read == original
    assert analysis.held == held
    assert analysis.unread == unread
    assert analysis.read.consumed == frozenset({("a.py", 2)})
    assert analysis.held == frozenset({("schema.py", 4)})
    assert published <= analysis.read.consumed
    assert analysis.protected.consumed == original.consumed | held
    assert calls == [sources]


def test_shared_schema_analysis_is_computed_once() -> None:
    sources = {"a.py": b'class Model(BaseModel):\n    """Schema text."""\n'}
    calls: list[Mapping[str, bytes]] = []

    def schemas(data: Mapping[str, bytes]) -> tuple[frozenset[tuple[str, int]], frozenset[tuple[str, int]], frozenset[str]]:
        calls.append(data)
        return schema_types.docstrings_of(data)

    read = comment_sources.analyze(sources, schemas=schemas)
    assert read.read == docstring_consumption.analyze(sources)
    assert calls == [sources]


def test_a_new_reader_observes_rewrites() -> None:
    sources = {"a.py": b'def used():\n    """Help."""\n    return 1\n', "reader.py": b"from a import used\nhelp(used)\n"}
    first = comment_sources.Reader(lambda: dict(sources))
    assert ("a.py", 2) in first.get().read.consumed
    sources["reader.py"] = b""
    second = comment_sources.Reader(lambda: dict(sources))
    assert ("a.py", 2) not in second.get().read.consumed


@pytest.mark.parametrize("records_published", [False, True])
def test_ruff_config_groups_and_comment_scan_share_analysis(repo: Repo, *, records_published: bool) -> None:
    repo.write("ruff.toml", '[lint]\nselect = ["D401"]\n')
    repo.write("nested/ruff.toml", '[lint]\nselect = ["D401"]\n')
    repo.write("a.py", 'def used():\n    """Returns help."""\n    return 1\n')
    repo.write("reader.py", "from a import used\nhelp(used)\n")
    repo.write("nested/unused.py", 'def unused():\n    """Returns prose."""\n    return 1\n')
    repo.write(
        "schema.py",
        'from dataclasses import dataclass\nclass Model(BaseModel):\n    """Published model."""\n    value: str\n'
        '@dataclass\nclass Record:\n    """Record prose."""\n    value: str\n',
    )
    calls: list[Mapping[str, bytes]] = []
    groups: list[list[str]] = []

    def analyze(sources: Mapping[str, bytes]) -> comment_sources.Analysis:
        calls.append(sources)
        return comment_sources.analyze(sources)

    def run(folder: Path, argv: list[str]) -> subprocess.CompletedProcess[str]:
        targets = [arg for arg in argv if arg.endswith(".py")]
        groups.append(targets)
        rows = [{"code": "D401", "filename": str(folder / path), "location": {"row": 2}, "message": "prose"} for path in targets]
        return subprocess.CompletedProcess(argv, 1, stdout=json.dumps(rows), stderr="")

    reader = comment_sources.Reader(lambda: comment_sources.python_sources(repo.root), analyze=analyze)
    found = findings.ruff(repo.root, repo.root, ["a.py", "nested/unused.py"], reader=reader, run=run)
    assert groups == [["a.py"], ["nested/unused.py"]]
    assert findings.counts(found) == {("ruff:D401", "nested/unused.py"): 1}
    targets = comment_sources.code(repo.root)
    hits = comment_ban.scan(repo.root, targets, records_published=records_published, reader=reader)
    assert hits == comment_ban.scan(repo.root, targets, records_published=records_published)
    assert [(hit.path, hit.rule) for hit in hits] == [
        ("nested/unused.py", "py-no-docstring"),
        ("schema.py", "py-schema-docstring" if records_published else "py-no-docstring"),
    ]
    assert len(calls) == 1


@pytest.mark.parametrize("change", ["rewrite", "extra-target", "invalid"])
def test_comment_scanning_recomputes_when_the_source_mapping_changes(repo: Repo, change: str) -> None:
    repo.write("a.py", 'def used():\n    """Returns help."""\n    return 1\n')
    repo.write("reader.py", "from a import used\nhelp(used)\n")
    calls: list[Mapping[str, bytes]] = []

    def analyze(sources: Mapping[str, bytes]) -> comment_sources.Analysis:
        calls.append(sources)
        return comment_sources.analyze(sources)

    reader = comment_sources.Reader(lambda: comment_sources.python_sources(repo.root), analyze=analyze)
    reader.get()
    targets = comment_sources.code(repo.root)
    if change == "rewrite":
        repo.write("reader.py", "")
    elif change == "invalid":
        repo.write("reader.py", "broken (\n")
    else:
        repo.write(".gitignore", "extra.py\n")
        repo.write("extra.py", '"""Unused prose."""\n')
        targets["extra.py"] = code_files.PYTHON
    hits = comment_ban.scan(repo.root, targets, records_published=True, reader=reader)
    assert hits == comment_ban.scan(repo.root, targets, records_published=True)
    assert len(calls) == 2
