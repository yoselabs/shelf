from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, escape_ledger, findings, gate_py
from blueprint.model_walk import walk_cache

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def _lower_ruff(repo: Path) -> int:
    if not (repo / findings.RECORD).is_file():
        return 0
    folder = gate_py.manifest(repo).parent
    files = gate_py.code(folder, code_files.PYTHON)
    picked = gate_py.changed(folder, [gate_py.everywhere(folder)], gate_py.LINT_CONFIGS, scope="changed")
    if files is None or picked is None:
        return 0
    changed = set(picked)
    _, prefix = gate_py.anchor(folder)
    recorded = escape_ledger.recorded_counts(findings.RECORD, findings.text_of(repo, findings.RECORD))
    targets = [file for file in files if file in changed]
    read = [posixpath.normpath(f"{prefix}{file}") for file in targets]
    rules = tuple(sorted({rule.removeprefix(f"{findings.RUFF}:") for rule, _ in recorded if rule.startswith(f"{findings.RUFF}:")}))
    found = findings.ruff(repo, folder, targets, rules=rules) if targets and rules else findings.Found(findings.RUFF, {})
    return findings.lower_changed(repo, found, approvals.local_today(), read)


@walk_cache()
def run(repo: Path, env: Mapping[str, str]) -> list[str]:
    if "PRE_COMMIT_TO_REF" in env:
        return []
    today = approvals.local_today()
    lines = []
    with walk_cache():
        view = escape_ledger.View(history=escape_ledger.History(repo))
        judged_ledgers = [
            (ledger, escape_ledger.judge(repo, today, ledger, view))
            for ledger, _ in escape_ledger.LEDGERS
            if (repo / ledger.record).is_file()
        ]
    for ledger, judged in judged_ledgers:
        if changed := escape_ledger.lower(repo, judged, ledger):
            lines.append(f"lowered {changed} counts in {ledger.record}: commit it with your change")
    changed = findings.lower_samples(repo, today)
    with walk_cache():
        changed += _lower_ruff(repo)
    if changed:
        lines.append(f"lowered {changed} counts in {findings.RECORD}: commit it with your change")
    return lines
