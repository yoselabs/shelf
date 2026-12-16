"""The suites a change reaches, and the key each passed under.

A change selects the packages it touches and, through the workspace graph, every package depending on them. A change anywhere the graph
cannot see (an unknown path, or a pytest plugin package that loads into every run) selects every package. Never a silent pass.
"""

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

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

LOCK_FILES_HASHED = ("uv.lock", "pyproject.toml", "conftest.py")
GIT_TIMEOUT = 600.0  # seconds one git call may take


def _fitness(repo: Path, changed: list[str], rules: Rules) -> list[str]:
    """The repo's own tests: whole when a gated test's input changed, else each file whose reads a change touched (unkeyed: always)."""
    if not rules.repo_tests:
        return []
    root = rules.repo_tests
    if any(matches(p, rules.gated_inputs) for p in changed):
        return [root]

    prefix = f"{root}/"
    if any(p.startswith(prefix) and not Path(p).name.startswith("test_") and not rules.star_covers(p) for p in changed):
        return [root]  # a helper, fixture or conftest no key names: any repo test may import it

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
    """The package directories `changed` reaches: the changed ones and, through the graph, everything depending on them.

    `lock` answers which packages the lock files changed for (see `lock_touched`); without it a lock change selects everything.
    A `changed` of None (the base is unknown) selects every package.
    """
    if changed is None:
        return set(workspace(repo)[0])
    return _reached(repo, changed, lock, rules or Rules.load(repo))


def _in_package(path: str, graph: dict[str, set[str]]) -> bool:
    parts = path.split("/")
    return parts[0] == "packages" and len(parts) > 2 and parts[1] in graph


def _mapped(path: str, graph: dict[str, set[str]], rules: Rules) -> set[str] | None:
    """The packages a `reads` entry maps `path` to; None when no entry does (or one names a package that is not there)."""
    readers = rules.readers(path)
    return readers if readers is not None and readers <= graph.keys() else None


def _reached(repo: Path, changed: list[str], lock: Callable[[], set[str] | None] | None, rules: Rules) -> set[str]:
    graph, plugins = workspace(repo)
    every = sorted(graph)
    touched: set[str] = set()
    from_lock: set[str] | None = None
    asked = False
    for path in changed:
        if _in_package(path, graph):
            touched.add(path.split("/")[1])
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
    return seen


def wideners(repo: Path, changed: list[str], rules: Rules | None = None) -> list[str]:
    """The changed paths no rule maps (not under `packages/`, not `no-effect`, not in `reads`): each alone selects every package.

    An untracked file left in the repo root is one (2026-12-16: `handover-*.md` turned a docs-only change into 109 of 109 suites).
    """
    rules = rules or Rules.load(repo)
    graph = workspace(repo)[0]
    return [
        p for p in changed if not _in_package(p, graph) and rules.observable(p) and p not in LOCK_FILES and _mapped(p, graph, rules) is None
    ]


def affected(
    repo: Path, changed: list[str] | None, lock: Callable[[], set[str] | None] | None = None, rules: Rules | None = None
) -> list[str]:
    """The pytest paths to run for `changed` (repo-relative paths); every suite when `changed` is None (unknown)."""
    rules = rules or Rules.load(repo)
    if changed is None:
        return everything(repo, rules)
    seen = affected_packages(repo, changed, lock, rules)
    tests = (f"packages/{d}/tests" for d in sorted(seen) if (repo / "packages" / d / "tests").is_dir())
    return [*_fitness(repo, changed, rules), *tests]


def everything(repo: Path, rules: Rules | None = None) -> list[str]:
    """The pytest paths of every suite, whatever changed: the repo's own tests as one folder, then each package's tests."""
    rules = rules or Rules.load(repo)
    graph, _ = workspace(repo)
    tests = (f"packages/{d}/tests" for d in sorted(graph) if (repo / "packages" / d / "tests").is_dir())
    return [*([rules.repo_tests] if rules.repo_tests else []), *tests]


def reach(repo: Path, count: int, exporter: Exporter = package_exports, rules: Rules | None = None) -> list[tuple[str, int, int]]:
    """For each of the last `count` first-parent commits: `(short sha, changed files, package suites it reaches)`.

    The selection a commit would have had: the same rules (`rules`, else each commit's own), the lock read against the
    commit's parent. A measure of how wide the
    gate runs, so a rule that quietly widens it (a lock rule once selected every package for 45 of 50 commits) shows up.
    """
    rows: list[tuple[str, int, int]] = []
    for line in _git(repo, "log", "--first-parent", f"-{count}", "--format=%h %p").splitlines():
        sha, _, parents = line.partition(" ")
        if not parents:  # a root commit has no parent to diff against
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


def _hash_tree(digest: hashlib._Hash, root: Path, base: Path) -> None:
    for path in sorted(p for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        digest.update(str(path.relative_to(base)).encode())
        digest.update(path.read_bytes())


def _exports(repo: Path, graph: dict[str, set[str]], exporter: Exporter) -> dict[str, str] | None:
    try:
        return exporter(repo, sorted(graph))
    except ExportError:
        return None


def _wanted(graph: dict[str, set[str]], rules: Rules | None, repo: Path) -> list[str]:
    """Every repo path a key can hash: each package folder, the root files the reads map names, the lock, the root pyproject, conftest."""
    mapped = {rel for name in graph for rel in (rules.read_files(repo, name) if rules else ())}
    return [*(f"packages/{name}" for name in sorted(graph)), *sorted(mapped), *LOCK_FILES_HASHED]


def _tree_ids(repo: Path, wanted: list[str], env: Mapping[str, str] | None) -> dict[str, str] | None:
    """`{path: git object id}` for the `wanted` paths of the working tree (one temp index, one `ls-tree`; no file is opened by us).

    None when `repo` is not a git repository or git fails: the caller then hashes the files themselves.
    """
    if env is None:
        return None
    tree = working_tree(repo, env)
    if tree is None:
        return None
    done = capture(["git", "ls-tree", "-z", tree, "--", *wanted], cwd=repo, env=env, timeout=GIT_TIMEOUT)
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
    """Hash of everything `package`'s tests can see: its files, its dependencies' files and resolved sets, the root inputs.

    The root files a package (or a dependency of it) is mapped to in `reads` are hashed too: a mapped file selects its readers, and
    a key blind to it would let them pass again unrun.

    With no exports (uv cannot answer) the whole lock and root pyproject stand in: any change to them invalidates every package.

    In a git repository the files are read as git's tree and blob ids of the working tree (tracked and untracked, not ignored), so
    nothing is opened per file; ignored files are not part of the key. Outside git, or with no `env` to run git in, every file is hashed.
    """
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
        if ids is not None:
            digest.update(f"{name}@{ids.get(f'packages/{name}', '')}".encode())
        else:
            _hash_tree(digest, repo / "packages" / name, repo)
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
    """`(path, key)` for each of `paths`: a package suite's key is its fingerprint; any other path has none and always runs."""
    graph, _ = workspace(repo)
    exports = _exports(repo, graph, exporter)
    rules = Rules.load(repo)
    ids = _tree_ids(repo, _wanted(graph, rules, repo), env) if any(p.startswith("packages/") for p in paths) else None
    return [(p, _fingerprint(repo, graph, p.split("/")[1], exports, rules, ids=ids) if p.startswith("packages/") else "") for p in paths]


def wide_alarm(repo: Path, paths: list[str]) -> str | None:
    """A warning when `paths` hold over half the package suites (`gate_runner.too_wide`), else None: a hub, or a rule that fans out."""
    total = len(workspace(repo)[0])
    suites = sum(1 for p in paths if p.startswith("packages/"))
    if too_wide(suites, total):
        return f"this change reaches {suites} of {total} package suites (over half): a hub, a bump or a config change; meant?"
    return None


def _git(repo: Path, *args: str) -> str:
    """What git prints; a failed git raises (it never means "no changes")."""
    done = capture(["git", *args], cwd=repo, timeout=GIT_TIMEOUT)
    if done.exit != 0:
        message = f"git {' '.join(args)} failed ({done.exit}): {one_line(done.text, 200)}"
        raise RuntimeError(message)
    return done.text


def merge_base(repo: Path) -> str | None:
    """The upstream merge-base; None when it is unknown (no upstream, git failed): the caller then takes everything."""
    return gate_changed.base(repo)


def changed_files(repo: Path) -> list[str] | None:
    """Files changed since the upstream merge-base, tracked and untracked, both paths of a move; None when the base is unknown.

    The one answer `gate_runner.changed` gives every step: an unknown base is "everything", never "nothing changed".
    """
    return gate_changed.changed(repo)
