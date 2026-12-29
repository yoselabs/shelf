from __future__ import annotations

from typing import TYPE_CHECKING

from any_arch import plant

from tools.scan_rules.atomic_writes import ATOMIC_WRITES

if TYPE_CHECKING:
    from pathlib import Path


def test_a_planted_mkstemp_and_os_replace_are_found_and_an_owner_is_not_scanned(tmp_path: Path) -> None:
    source = "import os, tempfile\ntempfile.mkstemp()\nos.replace('a', 'b')\nother.replace('a', 'b')\n"
    assert plant(ATOMIC_WRITES, tmp_path / "a", source) == {"pkg": [2, 3]}
    assert plant(ATOMIC_WRITES, tmp_path / "b", source, "packages/atomic-io/src/atomic_io/mod.py") == {}
