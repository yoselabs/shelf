from __future__ import annotations

import ast
from dataclasses import replace
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from gate_runner_python.graph import member_dirs
from gate_runner_python.graph import owner as _owner
from gate_runner_python.rules import SKIPPED_DIRS, Rules, _glob

if TYPE_CHECKING:
    from pathlib import Path


def _in_members(reference: str, directories: dict[str, str]) -> bool:
    head, slash, _ = reference.partition("/")
    return bool(slash) and head in {directory.partition("/")[0] for directory in directories.values()}


def _imports(tree: ast.AST, path: str, directories: dict[str, str]) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name.replace(".", "/") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix: list[str] = list(PurePosixPath(path).parent.parts)
            prefix = prefix[: len(prefix) - node.level + 1] if node.level else []
            base = "/".join([*prefix, *(node.module or "").split(".")]).rstrip("/")
            found.add(base)
            found.update(f"{base}/{alias.name}" for alias in node.names)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and (_in_members(node.value, directories) or all(part.isidentifier() for part in node.value.split(".")))
        ):
            found.add(node.value.replace(".", "/") if "/" not in node.value else node.value)
    return found


def _test_modules(test_files: set[str], directories: dict[str, str]) -> dict[str, set[str]]:
    modules: dict[str, set[str]] = {}
    for rel in test_files:
        if rel.endswith(".py"):
            module = rel[:-3].removesuffix("/__init__")
            modules.setdefault(module, set()).add(rel)
            modules.setdefault(PurePosixPath(module).name, set()).add(rel)
            if (owner := _owner(rel, directories)) is not None:
                modules.setdefault(module.removeprefix(directories[owner] + "/"), set()).add(rel)
    return modules


def _test_imports(
    repo: Path, files: list[str], test_files: set[str], directories: dict[str, str]
) -> dict[str, set[str]] | SyntaxError | OSError:
    modules = _test_modules(test_files, directories)
    imports: dict[str, set[str]] = {}
    for rel in (path for path in files if path.endswith(".py")):
        owner = _owner(rel, directories)
        try:
            tree = ast.parse((repo / rel).read_text(encoding="utf-8"), filename=rel)
        except (SyntaxError, OSError) as error:
            return error
        for reference in _imports(tree, rel, directories):
            candidates = modules.get(reference, set()) | ({reference} if reference in test_files else set())
            in_members = _in_members(reference, directories)
            if in_members and "/tests/" in reference:
                candidates.add(reference if reference.endswith(".py") or any(c in reference for c in "*?[") else reference + ".py")
            if not in_members and owner and any(p.startswith(f"{directories[owner]}/tests/") for p in candidates):
                candidates = {p for p in candidates if p.startswith(f"{directories[owner]}/tests/")}
            for target in candidates:
                imports.setdefault(rel, set()).add(target)
                imports[rel].update(
                    p for p in test_files if p.endswith("/__init__.py") and target.startswith(p.removesuffix("__init__.py"))
                )
    return imports


def _root_reads(rules: Rules, imports: dict[str, set[str]]) -> dict[str, tuple[str, ...]]:
    reads = {key: set(paths) for key, paths in rules.repo_reads.items()}
    for rel, targets in imports.items():
        if not rules.repo_tests or not rel.startswith(f"{rules.repo_tests}/"):
            continue
        name = PurePosixPath(rel).name
        if name.startswith("test_") and not rules.keyed(name):
            continue
        seen: set[str] = set()
        pending = list(targets)
        while pending:
            target = pending.pop()
            if target not in seen:
                seen.add(target)
                pending.extend(imports.get(target, ()))
        reads.setdefault(name if name.startswith("test_") else "*", set()).update(seen)
    return {key: tuple(sorted(paths)) for key, paths in reads.items()}


def _suite_targets(rel: str, targets: set[str], test_files: set[str], rules: Rules) -> set[str]:
    if rules.repo_tests and rel.startswith(f"{rules.repo_tests}/") and PurePosixPath(rel).name.startswith("test_"):
        return set()
    return targets if rel in test_files else {target for target in targets if not any(c in target for c in "*?[")}


def with_test_readers(repo: Path, rules: Rules, packages: set[str], plugins: set[str]) -> Rules:
    directories = member_dirs(repo)
    files = Rules(reads={"*": ("*",)}).read_files(repo, "*")
    files = [rel for rel in files if not SKIPPED_DIRS & set(rel.split("/"))]
    test_files = {rel for rel in files if (owner := _owner(rel, directories)) and rel.startswith(f"{directories[owner]}/tests/")}
    imports = _test_imports(repo, files, test_files, directories)
    if isinstance(imports, SyntaxError | OSError):
        return replace(
            rules,
            reads={**rules.reads, **{f"{d}/tests/*": tuple(sorted(packages)) for d in directories.values()}},
            repo_reads={**rules.repo_reads, "*": (*rules.repo_reads.get("*", ()), *(f"{d}/tests/*" for d in directories.values()))},
            known_files=tuple(files),
        )
    reads = {pattern: set(names) for pattern, names in rules.reads.items()}
    for plugin in plugins:
        reads.setdefault(f"{directories[plugin]}/tests/*", set()).update(packages)
    for rel, targets in imports.items():
        owner = _owner(rel, directories)
        for target in _suite_targets(rel, targets, test_files, rules):
            if _owner(target, directories) != owner or rel not in test_files:
                reads.setdefault(target, set()).update({owner} if owner and rel in test_files else packages)
    pending = [rel for rel in imports if rel in test_files]
    while pending:
        rel = pending.pop()
        readers = {name for pattern, names in reads.items() if _glob(rel, pattern) for name in names}
        for target in imports[rel]:
            before = set(reads.get(target, ()))
            reads.setdefault(target, set()).update(readers)
            if reads[target] != before and target in imports:
                pending.append(target)
    return replace(
        rules,
        reads={pattern: tuple(sorted(names)) for pattern, names in reads.items()},
        repo_reads=_root_reads(rules, imports),
        known_files=tuple(files),
    )
