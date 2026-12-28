from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from gate_runner_python.graph import member_paths

_ALLOWED: dict[str, str] = {
    "Outcome": (
        "a2effect's Outcome is the effect result protocol; any-agent and any-proc `Outcome` are their own result records, "
        "and neither imports a2effect"
    ),
    "Repo": (
        "git-porcelain's Repo is the public repository protocol; blueprint's Repo is a test helper "
        "(blueprint/testing.py) wrapping a throwaway git repo"
    ),
    "Run": (
        "any-pipeline's Run is what a stage needs from its run; blueprint's Run is the engine's result record, "
        "and blueprint does not import any-pipeline"
    ),
    "Store": (
        "any-pipeline's Store is the stage cache protocol; git-porcelain's is its in-memory fake object store "
        "and sqlite-store's is a table store; none imports another"
    ),
}


def _classes(source: str) -> list[tuple[str, bool]]:
    found: list[tuple[str, bool]] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            is_protocol = any(ast.unparse(base).split("[")[0].split(".")[-1] == "Protocol" for base in node.bases)
            found.append((node.name, is_protocol))
    return found


def _clashes(sources: dict[str, str]) -> dict[str, list[str]]:
    owners: dict[str, set[str]] = defaultdict(set)
    protocols: set[str] = set()
    for package, source in sources.items():
        for name, is_protocol in _classes(source):
            owners[name].add(package)
            if is_protocol:
                protocols.add(name)
    return {name: sorted(owners[name]) for name in sorted(protocols) if len(owners[name]) > 1}


def _shelf_sources(root: Path) -> dict[str, str]:
    sources: dict[str, list[str]] = defaultdict(list)
    for directory in member_paths(root).values():
        for path in (root / directory / "src").rglob("*.py"):
            sources[Path(directory).name].append(path.read_text(encoding="utf-8"))
    return {package: "\n".join(texts) for package, texts in sources.items()}


def scan(root: Path) -> list[str]:
    sources = _shelf_sources(root)
    if not sources:
        return ["no package sources found; the walk is vacuous"]
    clashes = _clashes(sources)
    problems = [
        f"{name}: Protocol name reused in another package ({pkgs}); rename one (they are different things) or merge"
        for name, pkgs in clashes.items()
        if name not in _ALLOWED
    ]
    problems += [f"{name}: allowlist entry no longer clashes; delete it" for name in sorted(set(_ALLOWED) - set(clashes))]
    return problems


def test_the_rule_flags_a_protocol_beside_a_class_of_the_same_name() -> None:
    sources = {
        "a": "from typing import Protocol\nclass Run(Protocol):\n    ...\nclass Gen[T](Protocol):\n    ...\n",
        "b": "class Run:\n    ...\nclass _Gen:\n    ...\nclass Plain:\n    ...\n",
        "c": "class Plain:\n    ...\nclass Gen:\n    ...\n",
    }
    assert _clashes(sources) == {"Gen": ["a", "c"], "Run": ["a", "b"]}
