from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from any_printable import one_line
from gate_runner import changed as gate_changed
from gate_runner.plan import too_wide
from gate_runner.state import working_tree
from stream_proc import capture

from gate_runner_python.graph import (
    LOCK_FILES,
    Exporter,
    ExportError,
    extract_base,
    package_exports,
    root_config,
    touched_between,
    workspace,
)
from gate_runner_python.rules import SKIPPED_DIRS, Rules, matches
from gate_runner_python.suite_reads import with_test_readers

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

LOCK_FILES_HASHED = ("uv.lock", "pyproject.toml", "conftest.py")
GIT_TIMEOUT = 600.0
PACKAGE_DOCS = (["README.md"], ["CHANGELOG.md"])


def _fitness(repo: Path, changed: list[str], rules: Rules) -> list[str]:
    if not rules.repo_tests:
        return []
    root = rules.repo_tests
    if any(matches(p, rules.gated_inputs) for p in changed):
        return [root]

    prefix = f"{root}/"
    if any(p.startswith(prefix) and not Path(p).name.startswith("test_") and not rules.star_covers(p) for p in changed):
        return [root]

    def runs(rel: str) -> bool:
        name = Path(rel).name
        reads = (f"{root}/{rel}", *rules.gated_reads.get(name, ()))
        if rules.is_gated(name):
            return any(p.startswith(reads) for p in changed)
        return not rules.keyed(name) or rules.reads_changed(name, f"{root}/{rel}", changed)

    base = repo / root
    every = sorted(p for p in base.rglob("test_*.py") if not SKIPPED_DIRS & set(p.relative_to(base).parts))
    return [p.relative_to(repo).as_posix() for p in every if runs(p.relative_to(base).as_posix())] if every else [root]


def affected_packages(
    repo: Path, changed: list[str] | None, lock: Callable[[], set[str] | None] | None = None, rules: Rules | None = None
) -> set[str]:
    if changed is None:
        return set(workspace(repo)[0])
    return _reached(repo, changed, lock, rules or Rules.load(repo))


def _in_package(path: str, graph: dict[str, set[str]]) -> bool:
    parts = path.split("/")
    return parts[0] == "packages" and len(parts) > 2 and parts[1] in graph


def _package_doc(path: str, graph: dict[str, set[str]]) -> bool:
    return _in_package(path, graph) and path.split("/")[2:] in PACKAGE_DOCS


def _mapped(path: str, graph: dict[str, set[str]], rules: Rules) -> set[str] | None:
    readers = rules.readers(path)
    return readers if readers is not None and readers <= graph.keys() else None


def _package_change(path: str, plugins: set[str], rules: Rules) -> tuple[set[str], set[str]]:
    owner = path.split("/")[1]
    if path.startswith(f"packages/{owner}/tests/") and path.endswith(".py"):
        return (rules.readers(path) or set()) | ({owner} if owner in plugins else set()), {owner}
    return {owner}, set()


def _reached(repo: Path, changed: list[str], lock: Callable[[], set[str] | None] | None, rules: Rules) -> set[str]:
    graph, plugins = workspace(repo)
    rules = rules if rules.known_files is not None else with_test_readers(repo, rules, set(graph), plugins)
    every = sorted(graph)
    touched: set[str] = set()
    private: set[str] = set()
    from_lock: set[str] | None = None
    asked = False
    for path in (p for p in changed if not _package_doc(p, graph)):
        if _in_package(path, graph):
            propagated, isolated = _package_change(path, plugins, rules)
            touched.update(propagated if propagated <= graph.keys() else every)
            private.update(isolated)
        elif not rules.observable(path):
            continue
        elif path in LOCK_FILES and lock is not None:
            if not asked:
                from_lock, asked = lock(), True
            touched.update(every if from_lock is None else from_lock & graph.keys())
        elif (readers := _mapped(path, graph, rules)) is not None:
            touched.update(readers)
        else:
            touched.update(every)
    if touched & plugins:
        touched.update(every)

    dependents: dict[str, set[str]] = {d: set() for d in graph}
    for d, deps in graph.items():
        for dep in deps:
            dependents[dep].add(d)
    queue, seen = list(touched), set(touched)
    while queue:
        for d in dependents[queue.pop()] - seen:
            seen.add(d)
            queue.append(d)
    return seen | private


def wideners(repo: Path, changed: list[str], rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    graph = workspace(repo)[0]
    return [
        p for p in changed if not _in_package(p, graph) and rules.observable(p) and p not in LOCK_FILES and _mapped(p, graph, rules) is None
    ]


def affected(
    repo: Path, changed: list[str] | None, lock: Callable[[], set[str] | None] | None = None, rules: Rules | None = None
) -> list[str]:
    rules = rules or Rules.load(repo)
    if changed is None:
        return everything(repo, rules)
    graph, plugins = workspace(repo)
    rules = with_test_readers(repo, rules, set(graph), plugins)
    seen = affected_packages(repo, changed, lock, rules)
    tests = (f"packages/{d}/tests" for d in sorted(seen) if (repo / "packages" / d / "tests").is_dir())
    return [*_fitness(repo, changed, rules), *tests]


def everything(repo: Path, rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    graph, _ = workspace(repo)
    tests = (f"packages/{d}/tests" for d in sorted(graph) if (repo / "packages" / d / "tests").is_dir())
    return [*([rules.repo_tests] if rules.repo_tests else []), *tests]


def reach(repo: Path, count: int, exporter: Exporter = package_exports, rules: Rules | None = None) -> list[tuple[str, int, int]]:
    rows: list[tuple[str, int, int]] = []
    for line in _git(repo, "log", "--first-parent", f"-{count}", "--format=%h %p").splitlines():
        sha, _, parents = line.partition(" ")
        if not parents:
            continue
        changed = _git(repo, "diff", "--name-only", "--no-renames", f"{sha}^", sha).splitlines()
        with tempfile.TemporaryDirectory() as old, tempfile.TemporaryDirectory() as new:
            try:
                extract_base(repo, f"{sha}^", Path(old))
                extract_base(repo, sha, Path(new))
            except ExportError:
                continue
            reached = affected_packages(Path(new), changed, lambda: touched_between(Path(old), Path(new), exporter), rules)
        rows.append((sha, len(changed), len(reached)))
    return rows


def _closure(graph: dict[str, set[str]], start: str) -> set[str]:
    seen, queue = {start}, [start]
    while queue:
        for dep in graph[queue.pop()] - seen:
            seen.add(dep)
            queue.append(dep)
    return seen


def _hash_tree(digest: hashlib._Hash, root: Path, base: Path, *, private_tests: Path | None = None) -> None:
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        if private_tests is not None and path.is_relative_to(private_tests) and path.suffix == ".py":
            continue
        digest.update(str(path.relative_to(base)).encode())
        digest.update(path.read_bytes())


def _exports(repo: Path, packages: set[str], exporter: Exporter) -> dict[str, str] | None:
    if not packages:
        return {}
    try:
        return exporter(repo, sorted(packages))
    except ExportError:
        return None


def _wanted(graph: dict[str, set[str]], rules: Rules | None, repo: Path) -> list[str]:
    mapped = {rel for name in graph for rel in (rules.read_files(repo, name) if rules else ())}
    return [*(f"packages/{name}" for name in sorted(graph)), *sorted(mapped), *LOCK_FILES_HASHED]


def _tree_ids(repo: Path, wanted: list[str], env: Mapping[str, str] | None) -> dict[str, str] | None:
    if env is None:
        return None
    tree = working_tree(repo, env)
    if tree is None:
        return None
    done = capture(["git", "ls-tree", "-r", "-z", tree, "--", *wanted], cwd=repo, env=env, timeout=GIT_TIMEOUT)
    if done.exit != 0:
        return None
    ids: dict[str, str] = {}
    for entry in done.text.split("\0"):
        meta, _, path = entry.partition("\t")
        if path:
            ids[path] = meta.split()[2]
    return ids


def fingerprint(
    repo: Path,
    graph: dict[str, set[str]],
    package: str,
    exports: dict[str, str] | None,
    rules: Rules | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> str:
    rules = with_test_readers(repo, rules or Rules.load(repo), set(graph), workspace(repo)[1])
    return _fingerprint(repo, graph, package, exports, rules, ids=_tree_ids(repo, _wanted(graph, rules, repo), env))


def _fingerprint(
    repo: Path, graph: dict[str, set[str]], package: str, exports: dict[str, str] | None, rules: Rules | None, *, ids: dict[str, str] | None
) -> str:
    digest = hashlib.sha256()

    def file(rel: str) -> None:
        if ids is not None:
            digest.update(ids.get(rel, "").encode())
        elif (repo / rel).is_file():
            digest.update((repo / rel).read_bytes())

    for name in sorted(_closure(graph, package)):
        prefix = f"packages/{name}/"
        if ids is not None:
            for rel, oid in sorted(ids.items()):
                if rel.startswith(prefix) and (name == package or not rel.startswith(f"{prefix}tests/") or not rel.endswith(".py")):
                    digest.update(f"{rel}@{oid}".encode())
        else:
            _hash_tree(
                digest, repo / "packages" / name, repo, private_tests=repo / "packages" / name / "tests" if name != package else None
            )
        if exports is not None:
            digest.update(f"{name}:{exports[name]}".encode())
        for rel in rules.read_files(repo, name) if rules else ():
            digest.update(f"root:{rel}".encode())
            file(rel)
    if exports is None:
        for rel in ("uv.lock", "pyproject.toml"):
            if ids is None and not (repo / rel).is_file():
                continue
            digest.update(rel.encode())
            file(rel)
    else:
        digest.update(root_config(repo / "pyproject.toml").encode())
    if (repo / "conftest.py").is_file() if ids is None else "conftest.py" in ids:
        digest.update(b"conftest.py")
        file("conftest.py")
    return digest.hexdigest()


def plan(repo: Path, paths: list[str], exporter: Exporter = package_exports, env: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    graph, plugins = workspace(repo)
    keyed = {name for p in paths if p.startswith("packages/") for name in _closure(graph, p.split("/")[1])}
    exports = _exports(repo, keyed, exporter)
    rules = with_test_readers(repo, Rules.load(repo), set(graph), plugins)
    ids = _tree_ids(repo, _wanted(graph, rules, repo), env) if any(p.startswith("packages/") for p in paths) else None
    return [(p, _fingerprint(repo, graph, p.split("/")[1], exports, rules, ids=ids) if p.startswith("packages/") else "") for p in paths]


def wide_alarm(repo: Path, paths: list[str]) -> str | None:
    total = len(workspace(repo)[0])
    suites = sum(1 for p in paths if p.startswith("packages/"))
    if too_wide(suites, total):
        return f"this change reaches {suites} of {total} package suites (over half): a hub, a bump or a config change; meant?"
    return None


def _git(repo: Path, *args: str) -> str:
    done = capture(["git", *args], cwd=repo, timeout=GIT_TIMEOUT)
    if done.exit != 0:
        message = f"git {' '.join(args)} failed ({done.exit}): {one_line(done.text, 200)}"
        raise RuntimeError(message)
    return done.text


def merge_base(repo: Path) -> str | None:
    return gate_changed.base(repo)


def changed_files(repo: Path) -> list[str] | None:
    return gate_changed.changed(repo)
