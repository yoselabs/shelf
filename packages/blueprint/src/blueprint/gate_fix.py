"""`just fix`: ruff's safe fixes and formatter over the files changed against the base, and the name of every file it touched.

Never the whole tree: a worker that formats everything rewrites files it never opened. When the changed files cannot be told (no git, no
gate_runner), it refuses rather than widen. The gate itself stays `--check`; this is the one command that writes.
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py, toolchain

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 3600.0  # seconds one ruff call may take


def _digests(repo: Path, files: list[str]) -> dict[str, str]:
    return {f: hashlib.sha256((repo / f).read_bytes()).hexdigest() for f in files if (repo / f).is_file()}


def _ruff_pass(repo: Path, verb: list[str], files: list[str]) -> int:
    cmd = [*toolchain.for_stack("python").argv("ruff", repo), *verb, "--no-force-exclude", *files]
    return subprocess.run(cmd, cwd=repo, check=False, timeout=_TIMEOUT).returncode


def _has_base(repo: Path) -> bool:
    """Whether the branch has an upstream merge-base: without one gate_runner answers every file, which `fix` must never take."""
    done = subprocess.run(["git", "merge-base", "HEAD", "@{upstream}"], cwd=repo, capture_output=True, check=False, timeout=60)
    return done.returncode == 0


def fix(repo: Path) -> int:
    """Fix and format the changed Python files; print each touched file. Exit 1 when a violation is left that no safe fix covers."""
    if not _has_base(repo):
        sys.stdout.write("fix: no upstream branch to diff against (set one), so every file would count; nothing touched\n")
        return 1
    code = gate_py.code(repo, code_files.PYTHON)
    picked = gate_py.changed(repo, [gate_py.everywhere(repo)], (), scope="changed")
    files = None if code is None or picked is None else [f for f in code if f in set(picked)]
    if files is None:
        sys.stdout.write("fix: cannot tell which files changed; nothing touched\n")
        return 1
    if not files:
        sys.stdout.write("fix: no Python file changed; nothing touched\n")
        return 0
    before = _digests(repo, files)
    _ruff_pass(repo, ["check", "--fix", "--exit-zero", "--quiet"], files)
    _ruff_pass(repo, ["format"], files)
    left = gate_py.judged_ruff(repo, files, only_these=True)
    touched = [f for f, digest in _digests(repo, files).items() if before.get(f) != digest]
    sys.stdout.write(f"fix: {len(files)} files read, {len(touched)} touched\n")
    for name in touched:
        sys.stdout.write(f"fixed {name}\n")
    return left
