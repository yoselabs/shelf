"""Historic base provenance is immutable package data, parsed once per process."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import render, rendered_header

if TYPE_CHECKING:
    import pytest


def test_historic_bases_are_loaded_once_for_different_consumer_bodies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / render.FOLDER / "base.just"
    target.parent.mkdir(parents=True)
    data = Path(rendered_header.__file__).with_name("shebang_bases.toml")
    bodies = [entry["body"] for entry in tomllib.loads(data.read_text())["base"]]
    reads: list[Path] = []
    original_read = Path.read_text

    def track_read(path: Path, *, encoding: str) -> str:
        if path == data:
            reads.append(path)
        return original_read(path, encoding=encoding)

    rendered_header._former_bodies.cache_clear()
    monkeypatch.setattr(Path, "read_text", track_read)
    try:
        for body in (*bodies, "consumer base\n", "another consumer base\n"):
            target.write_text(body)
            refused = rendered_header.part_refusals(tmp_path, {f"{render.FOLDER}/base.just": "# hash\ncurrent\n"}, [])
            assert bool(refused) == (body not in bodies)
        assert reads == [data]
    finally:
        rendered_header._former_bodies.cache_clear()
