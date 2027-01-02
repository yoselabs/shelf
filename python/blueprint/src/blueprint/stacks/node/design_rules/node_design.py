from __future__ import annotations

import sys
from collections import Counter
from dataclasses import replace
from importlib import import_module
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from blueprint import approvals, code_files, escape_ledger, escape_scan, findings
from blueprint.stacks.node.design_rules import design_ast, node_generated
from blueprint.tools.languages import ENDINGS

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from blueprint.comment_ban import Hit
    from blueprint.escape_scan import Key

RECORD = findings.RECORD
REGISTRY = (
    "blueprint.stacks.node.design_rules.node_env",
    "blueprint.stacks.node.design_rules.node_behavior",
    "blueprint.stacks.node.design_rules.node_coverage_sources",
    "blueprint.stacks.node.design_rules.node_features",
    "blueprint.stacks.node.design_rules.node_repositories",
    "blueprint.stacks.node.design_rules.node_contracts",
)
_COMMAND = "blueprint apply"


@runtime_checkable
class RuleModule(Protocol):
    RULES: tuple[str, ...]

    def scan(self, repo: Path, files: Sequence[str], all_files: Sequence[str], hits: Sequence[Hit]) -> Mapping[Key, tuple[str, ...]]: ...


def modules() -> tuple[RuleModule, ...]:
    out: list[RuleModule] = []
    for name in REGISTRY:
        module: object = import_module(name)
        if not isinstance(module, RuleModule):
            message = f"{name} must declare RULES and scan"
            raise TypeError(message)
        out.append(module)
    return tuple(out)


def _design_authored(repo: Path, files: Sequence[str]) -> list[str]:
    whole = code_files.authored([path for path in files if (repo / path).is_file() and not (repo / path).is_symlink()], repo)
    return node_generated.authored(repo, whole)


def scan(repo: Path, files: Sequence[str], all_files: Sequence[str]) -> dict[Key, tuple[str, ...]]:
    whole = _design_authored(repo, all_files)
    authored = [path for path in files if path in whole and ENDINGS.get(PurePosixPath(path).suffix) == code_files.NODE]
    hits = design_ast.scan(repo, [path for path in whole if ENDINGS.get(PurePosixPath(path).suffix) == code_files.NODE])
    found: dict[Key, tuple[str, ...]] = {}
    for module in modules():
        for key, lines in module.scan(repo, authored, whole, hits).items():
            if key[0] not in module.RULES or key[1] not in authored:
                message = f"{module}: finding outside its declared rules or judged files: {key}"
                raise ValueError(message)
            found[key] = (*found.get(key, ()), *lines)
    return found


def _design_record(repo: Path) -> dict[Key, int]:
    path = repo / RECORD
    return escape_ledger.recorded_counts(RECORD, path.read_text(encoding="utf-8") if path.is_file() else None)


def _base_record(repo: Path, base: str) -> dict[Key, int]:
    return escape_ledger.recorded_counts(RECORD, escape_scan.file_at(repo, base, RECORD))


def _seeded(repo: Path) -> frozenset[str]:
    base = escape_scan.base_of(repo)
    return findings.seeded(_design_record(repo)) | (findings.seeded(_base_record(repo, base)) if base else frozenset())


def pending(repo: Path) -> tuple[str, ...]:
    return tuple(sorted({rule for module in modules() for rule in module.RULES} - _seeded(repo)))


def sources(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.NODE)
    if files is None:
        message = "git cannot list the files of this repository"
        raise ValueError(message)
    return files


def plan(repo: Path) -> list[str]:
    files = code_files.listed(repo, code_files.NODE)
    if files is None:
        return []
    rules = {rule for module in modules() for rule in module.RULES}
    recorded = _design_record(repo)
    if not files and not findings.seeded(recorded):
        return []
    new = pending(repo)
    if not new and not any(count for (rule, _path), count in recorded.items() if rule in rules):
        return []
    found = scan(repo, files, files)
    judged_files = set(_design_authored(repo, files))
    granted = approvals.granted(repo, approvals.local_today())
    counts = {key: max(len(lines) - granted.get(key, 0), 0) for key, lines in found.items()}
    seeds = [
        f"seed {RECORD}: {rule}: "
        + (", ".join(f"{path}={count}" for (name, path), count in sorted(counts.items()) if name == rule) or "no findings")
        for rule in new
    ]
    lowered = [
        f"lower {RECORD}: {rule} {path}: {count} -> {counts.get((rule, path), 0)}"
        for (rule, path), count in sorted(recorded.items())
        if rule in rules and (path in judged_files or not (repo / path).exists()) and count > counts.get((rule, path), 0)
    ]
    return seeds + lowered


def _design_ledger(counts: Counter[Key]) -> escape_ledger.Ledger:
    rules = {rule for module in modules() for rule in module.RULES}

    def unbounded(repo: Path, base: str, _held: Mapping[Key, int]) -> Callable[[Key], bool]:
        seeded = findings.seeded(_base_record(repo, base))
        return lambda key: key[0] in rules and key[0] not in seeded

    return escape_ledger.Ledger(RECORD, _COMMAND, lambda _repo, _files: counts, None, lambda rule: rule in rules, unbounded)


def _judge_design_findings(repo: Path, files: Sequence[str], all_files: Sequence[str]) -> int:
    found = scan(repo, files, all_files)
    counts = Counter({key: len(lines) for key, lines in found.items()})
    selected = set(_design_authored(repo, files))
    rules = {rule for module in modules() for rule in module.RULES}
    judged = escape_ledger.judge(
        repo,
        approvals.local_today(),
        _design_ledger(counts),
        escape_ledger.View(scope=lambda key: key[0] in rules and (key[1] in selected or not (repo / key[1]).is_file())),
    )
    for key, lines in found.items():
        if any(f"`{key[0]}` in {key[1]}:" in issue for issue in judged.added):
            sys.stdout.write("\n".join(lines) + "\n")
    for issue in judged.problems:
        sys.stdout.write(f"node-design: {issue}; run `{_COMMAND}` to seed new rules or lower {RECORD}\n")
    return int(bool(judged.problems))


def _seed_design_findings(repo: Path) -> int:
    files = sources(repo)
    if not files and not findings.seeded(_design_record(repo)):
        return 0
    found = scan(repo, files, files)
    counts = Counter({key: len(lines) for key, lines in found.items()})
    judged_files = set(_design_authored(repo, files))
    ledger = _design_ledger(counts)

    def scope(key: Key) -> bool:
        return ledger.owns(key[0]) and (key[1] in judged_files or not (repo / key[1]).exists())

    history = escape_ledger.History(repo)
    judged = escape_ledger.judge(repo, approvals.local_today(), ledger, escape_ledger.View(scope=scope, history=history))
    if history.base is None:
        judged = replace(judged, grown=())
    seeded = _seeded(repo)
    recorded = _design_record(repo)
    granted = approvals.granted(repo, approvals.local_today())
    added = [
        key
        for key, count in counts.items()
        if key[0] in seeded
        and count > recorded.get(key, recorded.get((key[0], history.moved.get(key[1], key[1])), 0)) + granted.get(key, 0)
    ]
    if judged.grown or added:
        sys.stdout.write(f"node-design: refused, {RECORD} only shrinks\n")
        details = tuple(dict.fromkeys((*judged.grown, *(f"`{rule}` in {path}: count would rise" for rule, path in sorted(added)))))
        sys.stdout.write(f"node-design: {escape_ledger.summary(details)}\n")
        return 1
    rules = seeded | {rule for module in modules() for rule in module.RULES}
    kept = {key: count for key, count in recorded.items() if not scope(key)}
    debt = kept | judged.debt | {(f"{findings.SEED_PREFIX}{rule}", RECORD): 0 for rule in rules}
    return int(not escape_ledger.lock(repo, replace(judged, debt=debt, added=()), ledger))


def adopt(repo: Path) -> int:
    try:
        return _seed_design_findings(repo)
    except ValueError as exc:
        sys.stderr.write(f"node-design: {exc}\n")
        return 2


def judge(repo: Path, files: Sequence[str], all_files: Sequence[str]) -> int:
    try:
        return _judge_design_findings(repo, files, all_files)
    except ValueError as exc:
        sys.stderr.write(f"node-design: {exc}\n")
        return 2
