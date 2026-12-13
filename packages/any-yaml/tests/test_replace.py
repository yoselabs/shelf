"""Canonical file replacement through the public API."""

from __future__ import annotations

import stat
from typing import TYPE_CHECKING

import any_yaml
import pytest

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize("existing", [None, b"# authored\nz: 0\na: 1 # note\n", b"a: [broken", b"\xff\xfe"])
def test_replace_writes_exact_dump_bytes(tmp_path: Path, existing: bytes | None) -> None:
    path = tmp_path / "nested" / "fixture.yaml"
    if existing is not None:
        path.parent.mkdir()
        path.write_bytes(existing)
    data = {"a": "é\nsecond line", "entries": [1, None, True]}

    any_yaml.replace(path, data)

    assert path.read_bytes() == any_yaml.dump(data).encode("utf-8")
    assert list(path.parent.iterdir()) == [path]


def test_replace_preserves_mode_and_replaces_inode(tmp_path: Path) -> None:
    path = tmp_path / "fixture.yaml"
    path.write_text("old: value\n", encoding="utf-8")
    path.chmod(0o640)
    previous = tmp_path / "previous.yaml"
    previous.hardlink_to(path)

    any_yaml.replace(path, ["new"])

    assert previous.read_bytes() == b"old: value\n"
    assert path.read_bytes() == any_yaml.dump(["new"]).encode("utf-8")
    assert stat.S_IMODE(path.stat().st_mode) == 0o640
