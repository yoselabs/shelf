from __future__ import annotations

import json
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tools.workspace import repository

SHA = re.compile(r"[0-9a-f]{40}")
DIRECTORY = ".blueprint-replay"


@dataclass
class ReleaseRecord:
    started: int = field(default_factory=time.time_ns)
    sha: str = ""
    version: str = ""
    status: str = "running"
    corpus_diff: dict[str, object] = field(default_factory=dict)
    smoke: dict[str, object] = field(default_factory=dict)
    check_all: dict[str, object] = field(default_factory=lambda: {"status": "not run", "seconds": 0.0})
    steps: list[dict[str, object]] = field(default_factory=list)
    deviations: list[str] = field(default_factory=list)

    def write(self, repo: Path) -> Path:
        destination = repo / DIRECTORY / f"release-{self.version}-{self.started}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        return destination


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repository(repo), capture_output=True, check=True, timeout=300).stdout.decode("utf-8")


def worktrees(repo: Path) -> list[Path]:
    fields = git(repo, "worktree", "list", "--porcelain", "-z").split("\0")
    others = [Path(field.removeprefix("worktree ")) for field in fields if field.startswith("worktree ")]
    return list(dict.fromkeys([repo, *others]))


@dataclass(frozen=True)
class Evidence:
    sha: str
    data: dict[str, object]


def records(repo: Path, prefix: str) -> list[Evidence]:
    found: list[Evidence] = []
    pattern = re.compile(re.escape(prefix) + r"([0-9a-f]{40})\.json")
    for tree in worktrees(repo):
        for path in sorted((tree / DIRECTORY).glob(f"{prefix}*.json")):
            match = pattern.fullmatch(path.name)
            if not match:
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict) and data.get("sha") == match[1]:
                found.append(Evidence(match[1], data))
    return found


def clean_head(repo: Path) -> str | None:
    if git(repo, "status", "--porcelain").strip():
        return None
    return git(repo, "rev-parse", "HEAD^{commit}").strip()
