"""One owner for atomic file writes (constitution Article III; bead shelf-tyld.2).

`tempfile.mkstemp` and `os.replace` (the hand-rolled temp-file-then-swap) belong to atomic-io, and to
process-lock and the sqlite packages, which have their own reasons (a lock file, a database set-aside).
Everything else calls atomic-io. The whole-repo scan runs in the arch step (`tools/scan_rules`); only the planted checks live here.
The rule's rows would be the packages that call them today and have not been moved yet
(none now); a new row is a failure to explain, not a place to add a name.
"""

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
