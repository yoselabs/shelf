"""What the repo says about its own paths, read from `[tool.gate-runner.python]` in the root `pyproject.toml`.

```toml
[tool.gate-runner.python]
no-effect = ["docs/", "README.md"]    # paths no package test can observe
repo-tests = "tests"                   # whole-repo tests that always run (the fitness tests)

[tool.gate-runner.python.gated]           # repo tests that run only when something they read changed
tests = ["test_onboard_*"]             # file-name globs under `repo-tests`
inputs = ["tools/onboard/", "justfile"]
[tool.gate-runner.python.gated.reads]     # what one gated test reads beyond `inputs`
"test_onboard_beads.py" = ["packages/blueprint/src/blueprint/concerns/beads/backlog.py"]

[tool.gate-runner.python.repo-reads]      # what each repo test file reads (fnmatch on the file name -> path globs); `*` applies to all
"test_arch_*.py" = ["packages/*/src/*"]
"*" = ["conftest.py", "pyproject.toml"]

[tool.gate-runner.python.reads]           # a root file -> the packages whose tests read it (fnmatch, `*` crosses `/`)
".pre-commit-config.yaml" = ["blueprint"]
".config/blueprint/*" = ["blueprint", "gate-runner"]
```

A path entry is a file (`justfile`) or, with a trailing `/`, a directory prefix.
With no config every path outside `packages/` selects every package. A root file named in `reads` selects only the packages listed
(and, through the graph, their dependents); an empty list says no suite reads it. A name that is no package selects every package.
The reads map is a claim about the tests: `reads_audit` fails the gate when a test names a mapped file its package is not mapped for.
"""

from __future__ import annotations

import fnmatch
import tomllib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from gate_runner import changed as gate_changed

from gate_runner_python._toml import strs, table

if TYPE_CHECKING:
    from pathlib import Path

SKIPPED_DIRS = frozenset(
    {".git", ".claude", ".venv", ".pytest_cache", ".ruff_cache", ".hypothesis", ".import_linter_cache", "node_modules", "__pycache__"}
)


def matches(path: str, entries: tuple[str, ...]) -> bool:
    """`path` is an entry, or below a directory entry (one ending in `/`)."""
    return any(path == e or (e.endswith("/") and path.startswith(e)) for e in entries)


@dataclass(frozen=True)
class Rules:
    no_effect: tuple[str, ...] = ()
    repo_tests: str = ""
    gated_tests: tuple[str, ...] = ()
    gated_inputs: tuple[str, ...] = ()
    gated_reads: dict[str, tuple[str, ...]] = field(default_factory=dict)
    reads: dict[str, tuple[str, ...]] = field(default_factory=dict)
    repo_reads: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def load(cls, repo: Path) -> Rules:
        manifest = repo / "pyproject.toml"
        data: dict[str, object] = tomllib.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}
        section = table(table(table(data.get("tool")).get("gate-runner")).get("python"))
        gated = table(section.get("gated"))
        repo_tests = section.get("repo-tests")
        return cls(
            no_effect=strs(section.get("no-effect")),
            repo_tests=repo_tests if isinstance(repo_tests, str) else "",
            gated_tests=strs(gated.get("tests")),
            gated_inputs=strs(gated.get("inputs")),
            gated_reads={name: strs(paths) for name, paths in table(gated.get("reads")).items()},
            reads={pattern: strs(names) for pattern, names in table(section.get("reads")).items()},
            repo_reads={name: strs(paths) for name, paths in table(section.get("repo-reads")).items()},
        )

    def observable(self, path: str) -> bool:
        """False when no package test can see a change to `path`."""
        return not matches(path, self.no_effect)

    def keyed(self, name: str) -> bool:
        """Whether a `repo-reads` entry (other than `*`) names the repo test file `name`: an unkeyed test runs on every change."""
        return any(key != "*" and fnmatch.fnmatchcase(name, key) for key in self.repo_reads)

    # A pattern written `!path/*` says the test names that path without reading it (a skip list): the audit counts it as covered,
    # a change to it does not run the test.
    def reads_changed(self, name: str, own: str, changed: list[str]) -> bool:
        """Whether a keyed repo test must run: it changed, or a path it (or every keyed test, `*`) reads did."""
        patterns = [
            p
            for key, paths in self.repo_reads.items()
            if key == "*" or fnmatch.fnmatchcase(name, key)
            for p in paths
            if not p.startswith("!")
        ]
        return any(path == own or any(_glob(path, p) for p in patterns) for path in changed)

    def star_covers(self, path: str) -> bool:
        """Whether a `*` repo-reads entry names `path`: a change to it runs the keyed tests, which is the whole claim about a helper."""
        return any(_glob(path, p) for p in self.repo_reads.get("*", ()) if not p.startswith("!"))

    def is_gated(self, name: str) -> bool:
        return any(fnmatch.fnmatchcase(name, g) for g in self.gated_tests)

    def readers(self, path: str) -> set[str] | None:
        """The packages whose tests read root `path`, the union over every entry it matches; None when no entry names it."""
        hit = [names for pattern, names in self.reads.items() if _glob(path, pattern)]
        return {n for names in hit for n in names} if hit else None

    def read_files(self, repo: Path, package: str) -> list[str]:
        """The root files `package`'s tests read, as sorted repo-relative paths: what its key must hash."""
        found: set[str] = set()
        for pattern, names in self.reads.items():
            if package not in names:
                continue
            if not any(c in pattern for c in "*?["):
                if (repo / pattern.rstrip("/")).is_file():
                    found.add(pattern)
                elif pattern.endswith("/"):
                    found.update(_walk(repo, pattern.rstrip("/"), pattern))
                continue
            literal = pattern.split("*")[0].split("?")[0].split("[")[0]
            found.update(_walk(repo, literal.rpartition("/")[0], pattern))
        return sorted(found)


def _glob(path: str, pattern: str) -> bool:
    return path.startswith(pattern) if pattern.endswith("/") else fnmatch.fnmatchcase(path, pattern)


def _walk(repo: Path, base: str, pattern: str) -> list[str]:
    """The files under `base` (repo-relative) `pattern` matches.

    Listed through git (tracked plus untracked-not-ignored), so an ignored folder (`.claude/worktrees`, `.venv`,
    `node_modules`) is never scanned; outside git, `SKIPPED_DIRS` stands in for the ignore file.
    """
    start = repo / base if base else repo
    if not start.is_dir():
        return []
    prefix = f"{base}/" if base else ""
    return sorted(
        rel
        for rel in gate_changed.everything(repo)
        if rel.startswith(prefix) and not SKIPPED_DIRS & set(rel.split("/")[:-1]) and _glob(rel, pattern) and (repo / rel).is_file()
    )
