"""The writer of the receipt: marks, stage by stage of an apply, which files changed and who changed them (shelf-nbmm.172).

The writes of an apply are many (file writes, row fixes, the pinned engine's render, the pin migration), so none of them reports itself:
the record is the difference between two looks at the files git calls changed. A file whose bytes differ from the earlier look is
blueprint's, tagged with the stage or row that ran in between; one that is gone leaves the record; one that a later stage put back to
what git holds gets the entry it had before this apply (none if it had none). The receipt is part of the apply's
write set: it is written before the verification, and a failed apply's rollback puts it back with every other file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from blueprint import apply_transaction, receipt, shelf_sources

if TYPE_CHECKING:
    from pathlib import Path

_UNTRACKED = "??"


def _looks(repo: Path) -> dict[str, tuple[str | None, bool]] | None:
    """Path -> (sha256, new to git) of every changed or untracked file but the receipt; None outside a git repo."""
    changed = apply_transaction.changed_files(repo)
    if changed is None:
        return None
    return {
        rel: (receipt.digest(repo, rel), code in {_UNTRACKED, "A "})
        for rel, code in changed.items()
        if rel != receipt.FILE and not (repo / rel).is_symlink()
    }


@dataclass
class Recorder:
    """The receipt being built during one apply; inert (records nothing) outside a git repo."""

    repo: Path
    kept: dict[str, receipt.Entry]
    last: dict[str, tuple[str | None, bool]] | None
    version: str = field(default_factory=shelf_sources.blueprint_version)
    touched: set[str] = field(default_factory=set)  # the files this apply recorded: the ones whose hash must be the bytes on disk
    before: dict[str, receipt.Entry] = field(default_factory=dict)  # the receipt as it was before this apply

    @classmethod
    def begin(cls, repo: Path) -> Recorder:
        kept = receipt.load(repo)
        return cls(repo, kept, _looks(repo), before=dict(kept))

    def mark(self, row: str) -> None:
        """What changed since the last look belongs to `row`."""
        now = _looks(self.repo)
        if now is None or self.last is None:
            return
        for rel, (sha, new) in now.items():
            if sha is None or self.last.get(rel, (None, False))[0] == sha:
                continue
            prior = self.kept.get(rel)
            whole = (new and rel not in self.last) or (prior is not None and prior.write == receipt.CREATED)
            self.kept[rel] = receipt.Entry(rel, sha, row, self.version, receipt.CREATED if whole else receipt.MERGED)
            self.touched.add(rel)
        for rel in self.last:
            if not (self.repo / rel).exists():  # blueprint removed it
                self.kept.pop(rel, None)
            elif rel not in now:  # a later stage put it back to what git holds: the entry of before this apply
                self._unrecord(rel)
        self.last = now

    def _unrecord(self, rel: str) -> None:
        self.touched.discard(rel)
        if rel in self.before:
            self.kept[rel] = self.before[rel]
        else:
            self.kept.pop(rel, None)

    def finish(self) -> None:
        """Write the receipt when it differs from the one on disk; never touch it otherwise."""
        if self.last is None:
            return
        path = self.repo / receipt.FILE
        wanted = receipt.text(self.kept.values())
        try:
            if wanted == path.read_text(encoding="utf-8"):
                return
        except FileNotFoundError:
            if not wanted:
                return
        if wanted:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(wanted, encoding="utf-8")
        else:
            path.unlink(missing_ok=True)

    def disagreeing(self) -> list[str]:
        """The files this apply recorded whose bytes on disk are no longer the recorded hash: a receipt that lies (never expected)."""
        return sorted(rel for rel in self.touched if rel in self.kept and receipt.digest(self.repo, rel) != self.kept[rel].sha256)
