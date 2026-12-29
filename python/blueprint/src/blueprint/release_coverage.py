from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def clean_head(repo: Path) -> str | None:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=60)

    before = git("rev-parse", "HEAD")
    status = git("status", "--porcelain", "--untracked-files=normal")
    after = git("rev-parse", "HEAD")
    if before.returncode or status.returncode or after.returncode or status.stdout.strip() or before.stdout != after.stdout:
        return None
    return before.stdout.strip() or None


def _full_pass(root: Path, floor: float) -> bool:
    try:
        data: object = json.loads((root / "full-pass.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    record: dict[object, object] = data
    judged = record.get("floor")
    return isinstance(record.get("commit"), str) and isinstance(judged, int | float) and judged >= floor


@dataclass(frozen=True)
class ReleaseCoverage:
    root: Path
    commit: str
    floor: float | None
    inherited: dict[str, list[str]]

    @property
    def folder(self) -> Path:
        return self.root / self.commit

    @property
    def receipts(self) -> Path:
        return self.folder / "receipts.json"

    @property
    def coverage(self) -> Path:
        return self.folder / "coverage"

    @property
    def retry(self) -> Path:
        return self.folder / "retry.json"

    @classmethod
    def open(cls, root: Path, commit: str, floor: float | None) -> ReleaseCoverage:
        folder = root / commit
        folder.mkdir(parents=True, exist_ok=True)
        receipt = folder / "receipts.json"
        inherited_file = folder / "inherited.json"
        inherited: dict[str, list[str]] = {}
        fresh = not receipt.exists()
        lost = not fresh and (not inherited_file.is_file() or (floor is not None and not (folder / "coverage").is_file()))
        if fresh or lost:
            source = root / "receipts.json"
            reuse = fresh and source.is_file() and (floor is None or _full_pass(root, floor))
            data = source.read_text(encoding="utf-8") if reuse else "{}"
            receipt.write_text(data, encoding="utf-8")
            inherited_file.write_text(data, encoding="utf-8")
            (folder / "retry.json").unlink(missing_ok=True)
        if inherited_file.is_file():
            inherited = json.loads(inherited_file.read_text(encoding="utf-8")).get("receipts", {})
        previous = root / "last-commit"
        if not previous.is_file() or previous.read_text(encoding="utf-8") != commit:
            (folder / "retry.json").unlink(missing_ok=True)
        previous.write_text(commit, encoding="utf-8")
        return cls(root, commit, floor, inherited)

    def judge(self, plan: str) -> bool:
        return not any(key and key in self.inherited.get(path, []) for line in plan.splitlines() for path, _, key in [line.partition("\t")])

    def finish(self, code: int) -> None:
        (self.root / "receipts.json").write_text(self.receipts.read_text(encoding="utf-8"), encoding="utf-8")
        if code == 0 and self.floor is not None:
            pending = self.root / "full-pass.pending"
            pending.write_text(json.dumps({"commit": self.commit, "floor": self.floor}), encoding="utf-8")
            pending.replace(self.root / "full-pass.json")
