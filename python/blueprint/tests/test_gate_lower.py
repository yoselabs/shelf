from __future__ import annotations

import os
from typing import TYPE_CHECKING

from blueprint import gate_lower

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo


def test_lowering_discovers_once_and_sees_files_written_between_calls(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write(".config/escapes.json", "{}\n")
    repo.write(".config/constructs.json", "{}\n")
    repo.write("pyproject.toml", '[project]\nname = "demo"\nversion = "0"\n')
    scans: list[Path] = []
    real = os.walk

    def counting(top: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        scans.append(top)
        return real(top)

    monkeypatch.setattr(os, "walk", counting)
    assert gate_lower.run(repo.root, {}) == []
    assert scans.count(repo.root) == 1
    scans.clear()
    repo.write("nested/pyproject.toml", '[project]\nname = "nested"\nversion = "0"\n')
    assert gate_lower.run(repo.root, {}) == []
    assert scans.count(repo.root) == 1
