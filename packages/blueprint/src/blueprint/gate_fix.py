from __future__ import annotations

import hashlib
import subprocess
import sys
from typing import TYPE_CHECKING

from blueprint import code_files, gate_py, toolchain

if TYPE_CHECKING:
    from pathlib import Path

_TIMEOUT = 3600.0


def _digests(repo: Path, files: list[str]) -> dict[str, str]:
    return {f: hashlib.sha256((repo / f).read_bytes()).hexdigest() for f in files if (repo / f).is_file()}


def _ruff_pass(repo: Path, verb: list[str], files: list[str]) -> int:
    cmd = [*toolchain.for_stack("python").argv("ruff", repo), *verb, "--no-force-exclude", *files]
    return subprocess.run(cmd, cwd=repo, check=False, timeout=_TIMEOUT).returncode


def _has_base(repo: Path) -> bool:
    done = subprocess.run(["git", "merge-base", "HEAD", "@{upstream}"], cwd=repo, capture_output=True, check=False, timeout=60)
    return done.returncode == 0


def fix(repo: Path) -> int:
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
    if judged := code_files.laid_out(files):
        _ruff_pass(repo, ["format"], judged)
    left = gate_py.judged_ruff(repo, files, only_these=True)
    touched = [f for f, digest in _digests(repo, files).items() if before.get(f) != digest]
    sys.stdout.write(f"fix: {len(files)} files read, {len(touched)} touched\n")
    for name in touched:
        sys.stdout.write(f"fixed {name}\n")
    return left
