from __future__ import annotations

import posixpath
import subprocess
import sys
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files, comment_ban, gate_py, guard, owner_yes, preset, secret_scan, toolchain

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

_GIT_TIMEOUT = 60
_RUFF_TIMEOUT = 600


def _staged(repo: Path) -> list[str]:
    done = stream_proc.completed(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=_GIT_TIMEOUT,
    )
    if done.returncode != 0:
        raise secret_scan.ScanError(done.stderr.strip() or f"exit {done.returncode}")
    return [p for p in done.stdout.split("\0") if p]


def _secrets(repo: Path) -> int:
    try:
        leaks = secret_scan.scan_staged(repo)
    except secret_scan.ScanError as error:
        sys.stderr.write(f"secret scan: {error}\n")
        return 2
    for leak in leaks:
        sys.stderr.write(f"secret scan: {leak}\n")
    if leaks:
        sys.stderr.write(
            "secret scan: rotate what leaked (it is in git history once committed); a false positive goes in .config/gitleaks.toml\n"
        )
    return 1 if leaks else 0


def _run_ruff(folder: Path, files: list[str]) -> int:
    checked = gate_py.judged_ruff(folder, files, only_these=True)
    judged = code_files.laid_out(files, folder)
    if not judged:
        return checked
    done = stream_proc.completed(
        [*toolchain.for_stack("python").argv("ruff", folder), "format", "--check", "--no-force-exclude", *judged],
        cwd=folder,
        capture_output=True,
        text=True,
        check=False,
        timeout=_RUFF_TIMEOUT,
    )
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return max(checked, done.returncode)


def run(repo: Path, env: Mapping[str, str]) -> int:
    try:
        staged = _staged(repo)
    except (secret_scan.ScanError, OSError, subprocess.SubprocessError) as error:
        sys.stderr.write(f"hook: git diff --cached failed ({error}): the staged files are unknown, so the commit is refused\n")
        return 2
    codes = [_secrets(repo), guard.check(committed=False, env=env), owner_yes.judge_commit(repo)]
    folder = gate_py.manifest(repo).parent
    base = folder.relative_to(repo).as_posix()
    if ("pyproject.toml" if base == "." else f"{base}/pyproject.toml") in staged:
        codes.append(preset.check(repo))
    every = set(gate_py.code(folder, code_files.PYTHON) or [])
    if python := [p for p in (posixpath.relpath(s, base) for s in staged) if p in every]:
        codes.append(_run_ruff(folder, python))
    codes.append(comment_ban.judge(repo, sorted(staged)))
    return max(codes)
