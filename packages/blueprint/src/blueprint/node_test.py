"""`blueprint gate node-test`: the node folder's vitest files the change reaches, else every one (the node twin of `gate test`'s planner).

Before this, any change under the node folder reran every vitest file with the coverage floor (ogy's `ui/`: 31 files, 3.5 s without
coverage, 20.6 s with it; `vitest related` on one source file: ~1 s). The saving is mostly coverage, not selection, so the two go together:

- **Related run**: `vitest related --run --passWithNoTests <changed source files>`, never with `--coverage`. Measured on ogy: vitest scopes
  coverage to the changed files on a partial run, so the folder's whole-run floor (`thresholds`) fails a partial run that is fine
  (touching `tone.ts` alone: branches 50% against a floor of 84%).
- **Full run**: `vitest run`, with `--coverage` where the folder measures it: the floor is judged here. Full runs are the fallbacks
  below and the release gate (`ui::test-all`, rendered only with `[tool.blueprint.gate] release-gate = true`). A repo without the
  release gate gets the floor only on a fallback run: a floor can slip on a partial-run branch and shows at the next full run.

The changed files are the upstream merge-base's (`protected.base_of`, `protected.changed`: the one base definition of the Python planner,
the guards and the secret scan). Everything runs (run too much rather than too little) when:
- the base is unknown (no upstream, git failed): `base unknown: every test`, the Python planner's rule;
- a manifest, lockfile, `.npmrc`, vitest/vite/tsconfig config or tool-version file changed in the folder or above it, or a `mise.*`;
- a setup file changed (vitest runs it before every test, the import graph of a test never reaches it);
- a source file was deleted or moved (the related search starts from files that exist);
- a file in the folder is neither source nor a note (`.md`, `.txt`): a fixture or data file the import graph cannot see.
Source files outside the folder (a test importing `../docs/qa/x.ts`) are asked about too; other files outside it are ignored.
Stdlib only, like every module a rendered step runs.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from blueprint import protected

SOURCE = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte")
NOTES = (".md", ".txt")
CONFIG_NAMES = frozenset({"package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", ".npmrc", ".nvmrc", ".node-version"})
CONFIG_PREFIXES = ("vitest.config.", "vite.config.", "vitest.workspace.", "vitest.setup.")
GIT_TIMEOUT = 60.0
TIMEOUT = 1800.0  # seconds vitest may take
Execute = Callable[[list[str], Path], int]


@dataclass(frozen=True)
class Plan:
    """What to run: every test (`all`), the tests related to `files` (`related`), or nothing (`none`), and why."""

    mode: str
    files: tuple[str, ...]
    reason: str


def _above(directory: str, folder: str) -> bool:
    """Whether `directory` is the node folder or one above it (the root, `""`, is above every folder)."""
    return directory in ("", ".") or folder in (".", directory) or folder.startswith(f"{directory}/")


def _inside(path: str, folder: str) -> bool:
    return folder == "." or path.startswith(f"{folder}/")


def _trigger(path: str, folder: str) -> bool:
    """Whether this one file changes how every test runs, whatever the import graph says."""
    name = PurePosixPath(path).name
    directory = str(PurePosixPath(path).parent).replace("\\", "/")
    if name.startswith("mise.") or (name in CONFIG_NAMES | {".nvmrc"} and _above(directory, folder)):
        return True
    if _above(directory, folder) and (name.startswith(CONFIG_PREFIXES) or (name.startswith("tsconfig") and name.endswith(".json"))):
        return True
    return path.endswith(SOURCE) and _inside(path, folder) and "setup" in path.lower()


def plan(changed: Sequence[str] | None, folder: str, *, exists: Callable[[str], bool]) -> Plan:
    """The plan for the changed paths (relative to the repo root; None when the base is unknown) of the node `folder`."""
    if changed is None:
        return Plan("all", (), "base unknown: every test")
    related: list[str] = []
    for path in sorted(changed):
        name = PurePosixPath(path).name
        if _trigger(path, folder):
            return Plan("all", (), f"{name} changed ({path}): the import graph cannot say what it reaches")
        if path.endswith(SOURCE):
            if not exists(path):
                return Plan("all", (), f"{path} was deleted or moved: the related search starts from files that exist")
            related.append(path)
        elif _inside(path, folder) and not path.endswith(NOTES):
            return Plan("all", (), f"{name} changed ({path}): neither source nor a note, the import graph cannot see it")
    if related:
        return Plan("related", tuple(related), f"{len(related)} changed source file(s)")
    return Plan("none", (), "no node source changed")


def command(chosen: Plan, *, coverage: bool, root: Path) -> list[str]:
    """The vitest command: every test (with coverage where the folder measures it) or the related ones (never with coverage)."""
    if chosen.mode == "related":
        return ["pnpm", "exec", "vitest", "related", "--run", "--passWithNoTests", *(str(root / f) for f in chosen.files)]
    return ["pnpm", "exec", "vitest", "run", *(["--coverage"] if coverage else [])]


def _spawn(cmd: list[str], cwd: Path) -> int:
    return subprocess.run(cmd, cwd=cwd, check=False, timeout=TIMEOUT).returncode


def run(repo: Path, folder: str, *, coverage: bool, whole: bool, changed: Sequence[str] | None, execute: Execute = _spawn) -> int:
    """Plan from `changed` (the release run, `whole`, plans every test) and run vitest in the folder; vitest's exit code."""
    chosen = Plan("all", (), "release run: every test") if whole else plan(changed, folder, exists=lambda p: (repo / p).exists())
    sys.stdout.write(f"gate-note: {chosen.mode}: {chosen.reason}\n")
    if chosen.mode == "none":
        sys.stdout.write("skipped node tests: no node source changed\n")
        return 0
    return execute(command(chosen, coverage=coverage, root=repo), repo / folder)


def _top(start: Path) -> Path:
    done = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=start, capture_output=True, text=True, check=False, timeout=GIT_TIMEOUT
    )
    return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else start


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--repo", type=Path, help="the repo root (default: git's top level of the current folder)")
    parser.add_argument("--folder", help="the node folder relative to the repo (default: the current folder)")
    parser.add_argument("--coverage", action="store_true", help="every-test runs measure coverage (the folder has a floor)")
    parser.add_argument("--all", action="store_true", dest="whole", help="the release run: every test, whatever changed")
    args = parser.parse_args(argv)
    here = Path.cwd()
    repo = (args.repo or _top(here)).resolve()
    folder = args.folder or (os.path.relpath(here.resolve(), repo).replace(os.sep, "/"))
    base = None if args.whole else protected.base_of(repo)
    changed = protected.changed(repo, base) if base else None
    return run(repo, folder, coverage=args.coverage, whole=args.whole, changed=changed)


if __name__ == "__main__":
    sys.exit(main())
