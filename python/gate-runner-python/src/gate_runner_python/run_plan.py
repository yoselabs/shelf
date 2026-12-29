from __future__ import annotations

import fcntl
from dataclasses import dataclass
from typing import TYPE_CHECKING

from content_digest import digest_text
from gate_runner.receipts import execution_key

from gate_runner_python.graph import lock_touched, workspace
from gate_runner_python.rules import Rules
from gate_runner_python.select import changed_files, merge_base, plan, selection
from gate_runner_python.suite_reads import with_test_readers

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path


@dataclass(frozen=True)
class Selection:
    changed: list[str] | None
    packages: list[str]
    suites: list[tuple[str, str]]


def shared(repo: Path, cache: Path, compute: Callable[[], Selection], *, env: Mapping[str, str] | None = None) -> Selection:
    folder = cache / digest_text(str(repo.resolve()) + execution_key(repo, env or {}), length=64)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            suites = (folder / "plan").read_text(encoding="utf-8")
        except FileNotFoundError:
            result = compute()
            (folder / "changed").write_text("?" if result.changed is None else "\n".join(result.changed), encoding="utf-8")
            (folder / "packages").write_text("\n".join(result.packages), encoding="utf-8")
            pending = folder / "pending"
            pending.write_text("".join(f"{path}\t{key}\n" for path, key in result.suites), encoding="utf-8")
            pending.replace(folder / "plan")
            return result
        changed = (folder / "changed").read_text(encoding="utf-8")
        packages = (folder / "packages").read_text(encoding="utf-8").splitlines()
        rows = [line.partition("\t") for line in suites.splitlines()]
        return Selection(None if changed == "?" else changed.splitlines(), packages, [(path, key) for path, _, key in rows])


def build(repo: Path, env: Mapping[str, str]) -> Selection:
    graph, plugins = workspace(repo)
    rules = with_test_readers(repo, Rules.load(repo), set(graph), plugins)
    changed = changed_files(repo)

    def lock() -> set[str] | None:
        start = merge_base(repo)
        return None if start is None else lock_touched(repo, start)

    paths, packages = selection(repo, changed, lock, rules)
    return Selection(changed, sorted(packages), plan(repo, paths, env=env, rules=rules))
