from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

from any_arch import check
from gate_runner.pool_claims import cpu_activity, reserve_jobs
from gate_runner_python import reads_audit

from tools.scan_rules import arch_tests, atomic_writes, http_clients, stack_literals

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

_ROOT = Path(__file__).resolve().parents[2]


def _atomic_writes(root: Path) -> list[str]:
    try:
        check(atomic_writes.ATOMIC_WRITES, root)
    except AssertionError as error:
        return [str(error)]
    return []


def _http_clients(root: Path) -> list[str]:
    built = http_clients.bare_client_files(root)
    problems = [
        f"bare httpx client outside mcp-call/verbs: use http-fetch or list it with a reason: {rel}"
        for rel in sorted(http_clients.violations(built))
    ]
    problems += [f"no longer builds an httpx client: delete its entry: {rel}" for rel in sorted(http_clients.stale_entries(built))]
    problems += [f"{owner} no longer builds a client: drop it from the owners" for owner in http_clients.missing_owners(built)]
    if not http_clients.reasons_are_stated():
        problems.append("every listed test file must say `legitimate: <why>`")
    return problems


def _stack_literals(root: Path) -> list[str]:
    try:
        check(stack_literals.STACK_LITERALS, root)
    except AssertionError as error:
        return [str(error)]
    return []


def _reads_mapped(root: Path) -> list[str]:
    return [*reads_audit.audit(root), *reads_audit.audit_repo_tests(root)]


SCANS: dict[str, Callable[[Path], list[str]]] = {
    "arch-rules": arch_tests.problems,
    "atomic-writes": _atomic_writes,
    "http-clients": _http_clients,
    "reads-mapped": _reads_mapped,
    "stack-literals": _stack_literals,
}


def _job(name: str, root: Path, unit: str) -> tuple[str, list[str]]:
    return name, arch_tests.module_problems(root, unit) if unit else SCANS[name](root)


def run(
    root: Path,
    *,
    env: Mapping[str, str] | None = None,
    activity: Callable[[Path], float] = cpu_activity,
    executor: type[ProcessPoolExecutor] = ProcessPoolExecutor,
) -> dict[str, list[str]]:
    units = [(name, root, "") for name in SCANS if name != "arch-rules"]
    units += [("arch-rules", root, stem) for stem in arch_tests.modules(root)]
    found: dict[str, list[str]] = {name: [] for name in SCANS}
    with (
        reserve_jobs(min(8, len(units)), os.environ if env is None else env, _notice, activity=activity) as claim,
        executor(max_workers=claim.workers) as pool,
    ):
        for name, problems in pool.map(_job, *zip(*units, strict=True)):
            found[name] += problems
    return {name: problems for name, problems in found.items() if problems}


def _notice(message: str) -> None:
    sys.stderr.write(f"scan_rules: {message}\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scan_rules", description="Run the repo's whole-tree rule scans; changes nothing.")
    parser.add_argument("root", nargs="?", type=Path, default=_ROOT, help="repo root to scan (default: this repo)")
    failed = run(parser.parse_args(argv).root)
    for name, problems in failed.items():
        print(f"scan {name} failed:", *problems, sep="\n  ")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
