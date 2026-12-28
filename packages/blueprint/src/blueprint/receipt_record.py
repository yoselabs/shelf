from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from blueprint import apply_transaction, receipt, shelf_sources

if TYPE_CHECKING:
    from pathlib import Path

_UNTRACKED = "??"


def _looks(repo: Path) -> dict[str, tuple[str | None, bool]] | None:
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
    repo: Path
    kept: dict[str, receipt.Entry]
    last: dict[str, tuple[str | None, bool]] | None
    version: str = field(default_factory=shelf_sources.blueprint_version)
    touched: set[str] = field(default_factory=set)
    before: dict[str, receipt.Entry] = field(default_factory=dict)

    @classmethod
    def begin(cls, repo: Path) -> Recorder:
        kept = receipt.load(repo)
        return cls(repo, kept, _looks(repo), before=dict(kept))

    def mark(self, row: str, paths: frozenset[str] | None = None) -> None:
        now = _looks(self.repo)
        if now is None or self.last is None:
            return
        for rel, (sha, new) in now.items():
            if paths is not None and rel not in paths:
                continue
            if sha is None or self.last.get(rel, (None, False))[0] == sha:
                continue
            prior = self.kept.get(rel)
            whole = (new and rel not in self.last) or (prior is not None and prior.write == receipt.CREATED)
            self.kept[rel] = receipt.Entry(rel, sha, row, self.version, receipt.CREATED if whole else receipt.MERGED)
            self.touched.add(rel)
        for rel in self.last:
            if not (self.repo / rel).exists():
                self.kept.pop(rel, None)
            elif rel not in now:
                self._unrecord(rel)
        self.last = now

    def _unrecord(self, rel: str) -> None:
        self.touched.discard(rel)
        if rel in self.before:
            self.kept[rel] = self.before[rel]
        else:
            self.kept.pop(rel, None)

    def absorb(self) -> None:
        for rel in self.touched & set(self.kept):
            if sha := receipt.digest(self.repo, rel):
                self.kept[rel] = replace(self.kept[rel], sha256=sha)

    def finish(self) -> None:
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
        return sorted(rel for rel in self.touched if rel in self.kept and receipt.digest(self.repo, rel) != self.kept[rel].sha256)
