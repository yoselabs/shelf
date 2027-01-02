from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint.config_at import files_under
from blueprint.model_walk import walk_memo
from blueprint.module_decl import Module
from blueprint.profile import load_state
from blueprint.stacks.node import build_claims, node_gate, node_output_evidence
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.tools.languages import ENDINGS, NODE, PYTHON

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class _OutputProof:
    outputs: tuple[str, ...]
    problems: dict[str, str]


def _output_source_overlap(repo: Path, resolved: Path, folders: set[str]) -> str | None:
    source_folders = folders | {module.path for module in load_state(repo).modules if module.stack != NODE}
    for folder in sorted(source_folders):
        for name in (".", "src", "test", "tests"):
            source = (repo / folder / name).resolve()
            if source.is_dir() and source.is_relative_to(resolved):
                return f"overlaps source directory {source.relative_to(repo.resolve()).as_posix()!r}"
    for folder in folders:
        root = (repo / folder).resolve()
        if root.is_relative_to(resolved):
            return f"overlaps source module {folder!r}"
        for name in ("src", "test", "tests"):
            source = root / name
            if source.is_dir() and (resolved.is_relative_to(source) or source.is_relative_to(resolved)):
                return f"overlaps source directory {source.relative_to(repo.resolve()).as_posix()!r}"
    return None


def _node_output_problem(repo: Path, module: Module, folders: set[str], planned: node_gate.NodePlan | None) -> str | None:
    resolved = (repo / module.build).resolve()
    if not resolved.is_relative_to(repo.resolve()) or resolved != repo.resolve() / module.build:
        return "must be an inside-repo output without symlinked ancestors"
    sources = files_under(repo, module.build, tuple(suffix for suffix, language in ENDINGS.items() if language == PYTHON))
    if sources:
        return f"contains source file {sources[0]!r}"
    if overlap := _output_source_overlap(repo, resolved, folders):
        return overlap
    evidence = [e for e in node_output_evidence.discover(repo) if e.output == module.build]
    if evidence:
        return next((e.problem for e in evidence if e.problem), None)
    if (
        planned is None
        or planned.folder != module.path
        or planned.build != module.build
        or not any(step.rsplit("::", 1)[-1] in {"build-check", "ui-build-check"} for step in planned.steps)
    ):
        return "has no rendered build-check step proving generated output"
    return None


def _node_output_proof(repo: Path) -> _OutputProof:
    memo = walk_memo()
    known = None if memo is None else memo.get(("output-proof", repo))
    if isinstance(known, _OutputProof):
        return known
    modules = declarations(repo)
    folders = {part.folder for part in configured_parts(repo)} if modules else set()
    planned = {p.folder: p for p in node_gate.plans(repo)} if modules else {}
    problems = {m.path: reason for m in modules if (reason := _node_output_problem(repo, m, folders, planned.get(m.path))) is not None}
    outputs = {m.build for m in modules if m.path not in problems} | set(node_output_evidence.proved(repo))
    proof = _OutputProof(tuple(sorted(outputs)), problems)
    if memo is not None:
        memo["output-proof", repo] = proof
    return proof


def declarations(repo: Path) -> tuple[Module, ...]:
    return tuple(Module(folder, "node", build=output) for folder, output in build_claims.claims(repo).items())


def problem(repo: Path, module: Module) -> str | None:
    return _node_output_proof(repo).problems.get(module.path) if module.build else None


def proved(repo: Path) -> tuple[str, ...]:
    return _node_output_proof(repo).outputs
