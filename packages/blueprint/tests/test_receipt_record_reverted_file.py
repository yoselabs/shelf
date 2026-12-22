"""A file apply wrote and a later stage put back to what git holds keeps its old receipt entry (shelf-nbmm.221.32).

ogy's replay: the candidate engine wrote the new `issue-tracker.md` template, then the pinned engine's render wrote the old bytes, which are
the bytes of HEAD. The file left git's changed list, so no look saw the second write: the first entry stayed, hashing bytes no longer on
disk, and apply refused with 'the receipt does not match the bytes on disk'. The entry of a file that is back to HEAD is the one it had.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

from blueprint import receipt, receipt_record

if TYPE_CHECKING:
    from pathlib import Path

_OLD = "old template\n"
_NEW = "new template\n"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True, capture_output=True)


def _repo(root: Path, *, receipted: bool) -> None:
    _git(root, "init", "-q")
    (root / "doc.md").write_text(_OLD, encoding="utf-8")
    if receipted:
        entry = receipt.Entry("doc.md", receipt.digest(root, "doc.md") or "", "upgrade.shelf-pins", "0.1.0", receipt.MERGED)
        (root / receipt.FILE).parent.mkdir(parents=True)
        (root / receipt.FILE).write_text(receipt.text([entry]), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")


def _written_then_put_back(root: Path) -> receipt_record.Recorder:
    noted = receipt_record.Recorder.begin(root)
    (root / "doc.md").write_text(_NEW, encoding="utf-8")
    noted.mark("upgrade.shelf-pins")
    (root / "doc.md").write_text(_OLD, encoding="utf-8")
    noted.mark("render.pinned-blueprint")
    noted.finish()
    return noted


def test_a_file_put_back_to_head_keeps_the_entry_it_had(tmp_path: Path) -> None:
    _repo(tmp_path, receipted=True)
    before = (tmp_path / receipt.FILE).read_text(encoding="utf-8")
    noted = _written_then_put_back(tmp_path)
    assert noted.disagreeing() == []
    assert (tmp_path / receipt.FILE).read_text(encoding="utf-8") == before


def test_a_file_put_back_to_head_that_had_no_entry_gets_none(tmp_path: Path) -> None:
    _repo(tmp_path, receipted=False)
    noted = _written_then_put_back(tmp_path)
    assert noted.disagreeing() == []
    assert not (tmp_path / receipt.FILE).exists()
