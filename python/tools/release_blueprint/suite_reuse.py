from __future__ import annotations

import json
import subprocess
import sys
from typing import TYPE_CHECKING

from tools.release_blueprint import release_records, version_only

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

CHECK_ALL = ["uv", "run", "--project", "python", "just", "check-all"]
VERSION_TESTS = [
    "tests/test_catalog_release_is_current.py",
    "tests/test_release_inventory_is_current.py",
    "tests/test_tool_versions_export.py",
]


def _source(repo: Path, head: str | None) -> tuple[str | None, str]:
    if head is None:
        return None, "dirty tree"
    why = "no previous successful check-all guard"
    for evidence in release_records.records(repo, "check-all-"):
        if evidence.data.get("guard") != "check-all" or evidence.data.get("argv") != CHECK_ALL:
            continue
        problem = version_only.reason(repo, evidence.sha, head)
        if problem is None:
            return evidence.sha, why
        why = problem
    return None, why


def run(repo: Path, chain: str, guard: Callable[[str, list[str]], None]) -> str | None:
    head: str | None = None
    source: str | None = None
    why = "no previous successful check-all guard"
    try:
        head = release_records.clean_head(repo)
        source, why = _source(repo, head)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        why = f"cannot prove check-all reuse: {error}"
    if source is not None:
        sys.stdout.write(f"release: check-all reused from {source}; checking lock and version consistency\n")
        guard("lock-check", ["uv", "lock", "--check"])
        guard("version-consistency", ["uv", "run", "just", "test", *VERSION_TESTS])
        if release_records.clean_head(repo) == head:
            return source
        why = "tree or HEAD changed during version consistency checks"
    sys.stdout.write(f"release: full check-all: {why}\n")
    guard("check-all", ["env", f"BLUEPRINT_RELEASE_CHAIN={chain}", *CHECK_ALL])
    if head is not None and release_records.clean_head(repo) == head:
        destination = repo / release_records.DIRECTORY / f"check-all-{head}.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps({"sha": head, "guard": "check-all", "argv": CHECK_ALL}) + "\n", encoding="utf-8")
    else:
        sys.stdout.write("release: check-all pass not recorded: tree was dirty or HEAD moved\n")
    return None
