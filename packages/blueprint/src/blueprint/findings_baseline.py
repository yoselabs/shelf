from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, escape_ledger, findings, gate_py

if TYPE_CHECKING:
    from pathlib import Path

_SHOWN = 40


def _everything(repo: Path, folder: Path) -> tuple[findings.Found, findings.Found] | None:
    files = gate_py.code(folder, code_files.PYTHON)
    if files is None:
        return None
    if not files:
        return findings.Found(findings.RUFF, {}), findings.Found(findings.PYREFLY, {})
    return findings.ruff(repo, folder, files), findings.pyrefly(repo, folder, [*gate_py.search_paths(folder), *files])


def baseline(repo: Path, *, lock_it: bool) -> int:
    folder = gate_py.manifest(repo).parent
    found = _everything(repo, folder)
    if found is None:
        sys.stderr.write("baseline: git cannot list the files of this repository\n")
        return 2
    for one in found:
        for line in one.warnings:
            sys.stderr.write(f"{one.tool}: a warning fails the run: {line}\n")
        if one.failed:
            sys.stderr.write(f"{one.tool}: {one.failed}\n")
            return 2
    if not lock_it:
        return max(findings.judge(repo, one, None) for one in found)
    counts = findings.counts(found[0]) + findings.counts(found[1])
    held = findings.ledger(counts)
    judged = escape_ledger.judge(repo, approvals.local_today(), ledger=held)
    if not escape_ledger.lock(repo, judged, held):
        sys.stdout.write(f"baseline: refused, {findings.RECORD} only shrinks\n")
        sys.stdout.write("".join(f"baseline: {line}\n" for line in (*judged.grown, *judged.added)[:_SHOWN]))
        return 1
    sys.stdout.write(f"baseline: {findings.RECORD} holds {sum(judged.debt.values())} findings in {len(judged.debt)} (rule, file) pairs\n")
    return 1 if any(one.warnings for one in found) else 0
