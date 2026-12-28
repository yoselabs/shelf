from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from gate_runner_python.graph import repository

SHA = re.compile(r"[0-9a-f]{40}")
DIRECTORY = ".blueprint-replay"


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
