from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from blueprint import gate_units


def clean_head(repo: Path) -> str | None:
    return _head_proof(repo)[0]


def _head_proof(repo: Path) -> tuple[str | None, str]:
    outputs: list[str] = []
    for args in (("rev-parse", "HEAD"), ("status", "--porcelain", "--untracked-files=normal"), ("rev-parse", "HEAD")):
        command = ["git", *args]
        try:
            result = subprocess.run(command, cwd=repo, capture_output=True, text=True, check=False, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            return None, f"{' '.join(command)} failed: {str(error)[:240]!r}"
        if result.returncode:
            return None, f"{' '.join(command)} failed (exit {result.returncode}): {result.stderr[:240]!r}"
        outputs.append(result.stdout)
    before, status, after = outputs
    reasons: list[str] = []
    if status.strip():
        paths = status.splitlines()
        limit = 8
        shown = "; ".join(repr(path[:240]) for path in paths[:limit])
        remainder = f"; {len(paths) - limit} more paths" if len(paths) > limit else ""
        reasons.append(f"dirty paths: {shown}{remainder}")
    if before != after:
        reasons.append("HEAD moved during clean-tree proof")
    if not before.strip():
        reasons.append("git rev-parse HEAD returned no HEAD")
    return (None, "; ".join(reasons)) if reasons else (before.strip(), "")


def _full_pass(root: Path, floor: float) -> bool:
    try:
        data: object = json.loads((root / "full-pass.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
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


def for_chain(repo: Path, chain: str, floor: float | None, env: dict[str, str]) -> ReleaseCoverage | None:
    if re.fullmatch(r"blueprint-v[0-9]+\.[0-9]+\.[0-9]+", chain) is None:
        msg = f"invalid release chain: {chain}"
        raise ValueError(msg)
    head, reason = _head_proof(repo)
    if head is None:
        sys.stdout.write(f"release: clean HEAD not proven ({reason}); full suites run without release reuse\n")
        return None
    names = {dist.name for dist in metadata.distributions()}
    settings = {
        name: env.get(name)
        for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "COVERAGE_RCFILE", "COVERAGE_PROCESS_START")
    }
    identity = json.dumps(
        [
            sys.version,
            sys.executable,
            gate_units.identity_hash(Path(sys.executable).read_bytes()),
            settings,
            {name: metadata.version(name) for name in sorted(names)},
        ],
        sort_keys=True,
    )
    where = repo / ".blueprint-replay" / chain / gate_units.identity_hash(identity.encode())[:16]
    where.mkdir(parents=True, exist_ok=True)
    kept = ReleaseCoverage.open(where, head, floor)
    previous = where.parent / "last-attempt"
    identity = f"{where.name}/{head}"
    if not previous.is_file() or previous.read_text(encoding="utf-8") != identity:
        kept.retry.unlink(missing_ok=True)
    previous.write_text(identity, encoding="utf-8")
    sys.stdout.write(f"release: full-suite receipts {kept.receipts}; coverage belongs to {head}\n")
    return kept
