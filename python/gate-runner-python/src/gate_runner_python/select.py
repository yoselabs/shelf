from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from any_printable import one_line
from gate_runner import changed as gate_changed
from gate_runner.plan import too_wide
from gate_runner.receipts import execution_key, key
from gate_runner.state import working_tree
from stream_proc import capture

from gate_runner_python.graph import (
    LOCK_FILES,
    Exporter,
    ExportError,
    extract_base,
    local_path,
    member_dirs,
    owner,
    package_exports,
    root_config,
    touched_between,
    workspace,
    workspace_root,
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
    return _reached(repo, [local_path(repo, p) for p in changed], lock, rules or Rules.load(repo))


def _package_doc(path: str, graph: dict[str, str]) -> bool:
    name = owner(path, graph)
    if name is None:
        return False
    parts = path.removeprefix(graph[name] + "/").split("/")
    return parts in PACKAGE_DOCS or (parts[:-1] == ["changes"] and parts[-1].endswith(".md"))


def _mapped(path: str, graph: dict[str, set[str]], rules: Rules) -> set[str] | None:
    readers = rules.readers(path)
    return readers if readers is not None and readers <= graph.keys() else None


def _package_change(path: str, name: str, plugins: set[str], rules: Rules, directory: str) -> tuple[set[str], set[str]]:
    if path.startswith(f"{directory}/tests/") and path.endswith(".py"):
        return (rules.readers(path) or set()) | ({name} if name in plugins else set()), {name}
    return {name}, set()


def _reached(repo: Path, changed: list[str], lock: Callable[[], set[str] | None] | None, rules: Rules) -> set[str]:
    graph, plugins = workspace(repo)
    directories = member_dirs(repo)
    rules = rules if rules.known_files is not None else with_test_readers(repo, rules, set(graph), plugins)
    every = sorted(graph)
    touched: set[str] = set()
    private: set[str] = set()
    from_lock: set[str] | None = None
    asked = False
    for path in changed:
        if _package_doc(path, directories):
            continue
        if (name := owner(path, directories)) is not None:
            propagated, isolated = _package_change(path, name, plugins, rules, directories[name])
            touched.update(propagated if propagated <= graph.keys() else every)
            private.update(isolated)
            continue
        if not rules.observable(path):
            continue
        if path in LOCK_FILES and lock is not None:
            if not asked:
                from_lock, asked = lock(), True
            touched.update(every if from_lock is None else from_lock & graph.keys())
        elif (readers := _mapped(path, graph, rules)) is not None:
            touched.update(readers)
        else:
            touched.update(every)
    return _dependents(graph, touched | (set(every) if touched & plugins else set())) | private


def _dependents(graph: dict[str, set[str]], touched: set[str]) -> set[str]:
    dependents: dict[str, set[str]] = {d: set() for d in graph}
    for d, deps in graph.items():
        for dep in deps:
            dependents[dep].add(d)
    queue, seen = list(touched), set(touched)
    while queue:
        for d in dependents[queue.pop()] - seen:
            seen.add(d)
            queue.append(d)
    return seen


def wideners(repo: Path, changed: list[str], rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    graph = workspace(repo)[0]
    directories = member_dirs(repo)
    return [
        path
        for path in changed
        if owner(local := local_path(repo, path), directories) is None
        and rules.observable(local)
        and local not in LOCK_FILES
        and _mapped(local, graph, rules) is None
    ]


def affected(
    repo: Path, changed: list[str] | None, lock: Callable[[], set[str] | None] | None = None, rules: Rules | None = None
) -> list[str]:
    return selection(repo, changed, lock, rules)[0]


def selection(
    repo: Path, changed: list[str] | None, lock: Callable[[], set[str] | None] | None = None, rules: Rules | None = None
) -> tuple[list[str], set[str]]:
    rules = rules or Rules.load(repo)
    if changed is None:
        return everything(repo, rules), set(workspace(repo)[0])
    changed = [local_path(repo, p) for p in changed]
    graph, plugins = workspace(repo)
    rules = rules if rules.known_files is not None else with_test_readers(repo, rules, set(graph), plugins)
    seen = _reached(repo, changed, lock, rules)
    directories = member_dirs(repo)
    tests = (f"{directories[d]}/tests" for d in sorted(seen) if (repo / directories[d] / "tests").is_dir())
    return [*_fitness(repo, changed, rules), *tests], seen


def everything(repo: Path, rules: Rules | None = None) -> list[str]:
    rules = rules or Rules.load(repo)
    graph, _ = workspace(repo)
    directories = member_dirs(repo)
    tests = (f"{directories[d]}/tests" for d in sorted(graph) if (repo / directories[d] / "tests").is_dir())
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
            root = workspace_root(Path(new))
            prefix = root.relative_to(Path(new)).as_posix()
            local = [p.removeprefix(prefix + "/") for p in changed] if prefix != "." else changed
            reached = affected_packages(root, local, lambda: touched_between(Path(old), Path(new), exporter), rules)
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
    directories = member_dirs(repo)
    return [*(directories[name] for name in sorted(graph)), *sorted(mapped), *LOCK_FILES_HASHED]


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
    ids = _tree_ids(repo, _wanted(graph, rules, repo), env)
    return key(
        content=_fingerprint(repo, graph, package, exports, rules, directories=member_dirs(repo), ids=ids),
        execution=execution_key(repo, env or {}),
    )


def _fingerprint(
    repo: Path,
    graph: dict[str, set[str]],
    package: str,
    exports: dict[str, str] | None,
    rules: Rules | None,
    *,
    directories: dict[str, str],
    ids: dict[str, str] | None,
) -> str:
    digest = hashlib.sha256()

    def file(rel: str) -> None:
        if ids is not None:
            digest.update(ids.get(rel, "").encode())
        elif (repo / rel).is_file():
            digest.update((repo / rel).read_bytes())

    for name in sorted(_closure(graph, package)):
        directory = directories[name]
        prefix = f"{directory}/"
        if ids is not None:
            for rel, oid in sorted(ids.items()):
                if rel.startswith(prefix) and (name == package or not rel.startswith(f"{prefix}tests/") or not rel.endswith(".py")):
                    digest.update(f"{rel}@{oid}".encode())
        else:
            _hash_tree(digest, repo / directory, repo, private_tests=repo / directory / "tests" if name != package else None)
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


def plan(
    repo: Path, paths: list[str], exporter: Exporter = package_exports, env: Mapping[str, str] | None = None, *, rules: Rules | None = None
) -> list[tuple[str, str]]:
    graph, plugins = workspace(repo)
    directories = member_dirs(repo)
    keyed = {name for p in paths if (package := owner(p, directories)) is not None for name in _closure(graph, package)}
    exports = _exports(repo, keyed, exporter)
    rules = rules or Rules.load(repo)
    rules = rules if rules.known_files is not None else with_test_readers(repo, rules, set(graph), plugins)
    ids = _tree_ids(repo, _wanted(graph, rules, repo), env) if keyed else None
    execution = execution_key(repo, env or {})
    tree = working_tree(repo, env) if env is not None and any(owner(p, directories) is None for p in paths) else None
    return [
        (
            p,
            key(content=_fingerprint(repo, graph, package, exports, rules, directories=directories, ids=ids), execution=execution)
            if (package := owner(p, directories))
            else key(tree=tree, execution=execution, path=p)
            if tree
            else "",
        )
        for p in paths
    ]


def wide_alarm(repo: Path, paths: list[str]) -> str | None:
    total = len(workspace(repo)[0])
    directories = member_dirs(repo)
    suites = sum(1 for p in paths if owner(p, directories) is not None)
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
