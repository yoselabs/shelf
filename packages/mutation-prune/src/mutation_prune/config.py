"""Where a prune run reads and writes: every path and name a consumer would otherwise hardcode."""

from __future__ import annotations

import fnmatch
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from content_digest import digest_text

if TYPE_CHECKING:
    from collections.abc import Mapping

# Child processes the suite spawns are measured by pytest-cov's own subprocess hook, which starts the
# child's coverage in the context of the test that spawned it. `patch = ["subprocess"]` is left out on
# purpose: coverage's own .pth would start a second, context-less tracer first and the child's lines
# would land in no test.
DEFAULT_COVERAGE_CONFIG = """[tool.coverage.run]
branch = false
sigterm = true
"""


@dataclass(frozen=True)
class Domains:
    """The prune's map of a project: which source modules each domain owns, and what a run leaves out."""

    domains: dict[str, tuple[str, ...]]
    skip: tuple[str, ...] = ()
    exclude_marks: tuple[str, ...] = ()
    scenarios: tuple[str, ...] = ()

    def modules(self, source: str, domain: str) -> list[str]:
        if domain not in self.domains:
            msg = f"unknown domain {domain!r}; known: {', '.join(self.domains)}"
            raise KeyError(msg)
        return [f"{source}/{m}" for m in self.domains[domain]]

    def domain_of_file(self, source: str, path: str) -> str | None:
        for name, modules in self.domains.items():
            if any(fnmatch.fnmatch(path, f"{source}/{m}") for m in modules):
                return name
        return None

    def marks_expr(self) -> str:
        return " and ".join(f"not {m}" for m in self.exclude_marks)

    def skipped(self, test_id: str) -> bool:
        path = test_id.split("::", 1)[0]
        return any(fnmatch.fnmatch(path, g) for g in self.skip)

    def is_scenario(self, test_id: str) -> bool:
        return any(test_id.startswith(prefix) for prefix in self.scenarios)


def load_domains(path: Path) -> Domains:
    """Read a domains file: top-level `skip`, `exclude_marks`, `scenarios`, and `[domains.<name>] modules`."""
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return Domains(
        domains={name: tuple(d["modules"]) for name, d in raw["domains"].items()},
        skip=tuple(raw.get("skip", ())),
        exclude_marks=tuple(raw.get("exclude_marks", ())),
        scenarios=tuple(raw.get("scenarios", ())),
    )


def default_state_dir(cache_home: Path, cache_name: str, root: Path) -> Path:
    """One state folder per checkout under `cache_home/cache_name`, so two worktrees never share a mutants tree."""
    resolved = root.resolve()
    return cache_home / cache_name / f"{resolved.name}-{digest_text(str(resolved), length=8)}"


@dataclass(frozen=True)
class PruneConfig:
    """Everything about the project under test, as parameters.

    `source` is the package folder relative to `root` (`src/mypkg`); its last part is the package
    coverage measures, its parent is mutmut's source path. `state_dir` holds the per-checkout copy,
    mutants and result cache (`default_state_dir` names one). `env` is the environment every child
    process starts from; the edge that owns the process environment passes it in.
    """

    root: Path
    source: str
    domains: Domains
    state_dir: Path
    env: Mapping[str, str]
    tests_dir: str = "tests"
    out_dir: Path | None = None
    coverage_config: Path | None = None
    also_copy: tuple[str, ...] = ("README.md", "docs/")
    tmp_root: Path | None = None
    workers: int = 2
    suite_timeout: float = 6 * 3600
    git_timeout: float = 120

    @property
    def package(self) -> str:
        return Path(self.source).name

    @property
    def source_parent(self) -> str:
        return Path(self.source).parent.as_posix()

    def out_root(self) -> Path:
        return self.out_dir if self.out_dir is not None else self.root / ".prune"

    def tmp(self) -> str:
        return str(self.tmp_root) if self.tmp_root is not None else tempfile.gettempdir()


@dataclass(frozen=True)
class Workspace:
    """One domain's folders: stage A's tree and results in `a/`, stage B's in `b/`, shared contexts in `ctx/`."""

    state: Path
    domain: str

    @property
    def dom(self) -> Path:
        return self.state / self.domain

    @property
    def ctx(self) -> Path:
        return self.state / "ctx"

    @property
    def tree(self) -> Path:
        return self.dom / "a" / "tree"

    @property
    def mutants(self) -> Path:
        return self.tree / "mutants"

    def stage_dir(self, tag: str) -> Path:
        return self.dom / ("a" if tag.startswith("a") else "b")
