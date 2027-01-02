from __future__ import annotations

import sys
from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, comment_ban, comment_frozen, comment_sources, escape_ledger, findings, gate_py
from blueprint.model_walk import walk_cache
from blueprint.stacks.node import gate_js, node_gate, node_lint
from blueprint.stacks.node.tools import typescript as typescript_tool

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.escape_scan import Key


@walk_cache()
def _scripted(repo: Path) -> list[findings.Found] | None:
    loose = gate_js.loose(repo)
    if loose is None:
        return None
    out = [gate_js.lint_loose(repo, loose).judging(loose)] if loose else []
    if (typed := node_lint.loose_tsc(repo, gate_js.untyped(repo, loose))) is not None:
        out.append(typed)
    for plan in node_gate.plans(repo):
        where = repo / plan.folder
        if node_gate.biome_config(repo, plan.folder):
            out.append(node_lint.folder_biome(repo, where))
        if (where / typescript_tool.TSCONFIG).is_file():
            out.append(node_lint.tsc(repo, where))
    return [findings.merged(tool, [one for one in out if one.tool == tool]) for tool in dict.fromkeys(one.tool for one in out)]


def _everything(repo: Path, folder: Path) -> list[findings.Found] | None:
    scripted = _scripted(repo)
    if scripted is None:
        return None
    python = _python_findings(repo, folder)
    if python is None:
        return None
    files = comment_sources.code(repo)
    hits = comment_ban.scan(repo, files, records_published=True)
    comments = comment_frozen.measured(comment_ban.over(repo, hits, approvals.local_today())).judging(files)
    return [*python, *scripted, comments]


def _python_findings(repo: Path, folder: Path) -> list[findings.Found] | None:
    files = gate_py.code(folder, code_files.PYTHON)
    if files is None:
        return None
    if not files:
        return [findings.Found(findings.RUFF, {}), findings.Found(findings.PYREFLY, {})]
    judged = frozenset((folder / path).resolve().relative_to(repo.resolve()).as_posix() for path in files)
    return [
        found.judging(judged)
        for found in (findings.ruff(repo, folder, files), findings.pyrefly(repo, folder, files, search_paths=gate_py.search_paths(folder)))
    ]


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
        return max(findings.judge(repo, one, list(one.judged_files)) for one in found)
    counts: Counter[Key] = Counter()
    for one in found:
        counts.update(findings.counts(one))
    recorded = escape_ledger.recorded_counts(findings.RECORD, findings.text_of(repo, findings.RECORD))
    granted = approvals.granted(repo, approvals.local_today())
    grew = tuple(
        f"`{rule}` in {path}: {count}, allowed {recorded[rule, path] + granted.get((rule, path), 0)}"
        for (rule, path), count in sorted(counts.items())
        if (rule, path) in recorded and count > recorded[rule, path] + granted.get((rule, path), 0)
    )
    judged_files = {one.tool: one.judged_files for one in found if not one.failed and not one.warnings}
    preserved = {key: count for key, count in recorded.items() if key[1] not in judged_files.get(key[0].partition(":")[0], frozenset())}
    for key, count in preserved.items():
        counts[key] = count + granted.get(key, 0)
    held = findings.ledger(counts)
    judged = escape_ledger.judge(repo, approvals.local_today(), ledger=held)
    judged = replace(judged, debt=judged.debt | preserved)
    if grew or not escape_ledger.lock(repo, judged, held):
        sys.stdout.write(f"baseline: refused, {findings.RECORD} only shrinks\n")
        details = tuple(dict.fromkeys((*grew, *judged.grown, *judged.added)))
        sys.stdout.write(f"baseline: {escape_ledger.summary(details)}\n")
        return 1
    sys.stdout.write(f"baseline: {findings.RECORD} holds {sum(judged.debt.values())} findings in {len(judged.debt)} (rule, file) pairs\n")
    return 1 if any(one.warnings for one in found) else 0
