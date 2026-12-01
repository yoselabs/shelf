#!/usr/bin/env python3
"""Run a real consumer's gate against THIS shelf tree, before a blueprint tag.

`corpus-diff` compares rendered files only, so an engine break that still renders passes it. This makes a throwaway git worktree of the
consumer's `origin/main` (its own checkout is never touched), repoints every shelf source of its `backend/pyproject.toml` at this working
tree, and runs the cheap gate there: `blueprint gate test` collecting only, then the `blueprint check` audit. One line per command with exit
code and seconds; non-zero when any command exits non-zero. The worktree is removed afterwards. Stdlib only.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

SHELF = Path(__file__).resolve().parents[2]
# a2kay is the corpus's anchor (`.config/corpus-diff/corpus.toml` names it; the corpus root is ~/Workspaces).
DEFAULT_CONSUMER = Path.home() / "Workspaces" / "a2kay"
PROJECT = "backend"
TAIL = 25  # lines of a failing command's output to show when no row line names the failure
ROWS_SHOWN = 60  # failing rows of one command to show
# A blueprint row that did not pass: its verdict word (`failing`, `not set up`) anywhere in the line.
ROW_NOT_PASSING = re.compile(r"\b(?:failing|not set up)\b")
TIMEOUT = 1800.0  # seconds one command may take: a cold install of the consumer is slow, a hang must not hang the release
# One shelf source line of the consumer's `[tool.uv.sources]`: `name = { git = ".../shelf", subdirectory = "packages/x", tag = "..." }`.
SHELF_SOURCE = re.compile(
    r'^(?P<name>[\w.-]+)\s*=\s*\{\s*git\s*=\s*"[^"]*/shelf(?:\.git)?"\s*,\s*subdirectory\s*=\s*"(?P<sub>[^"]+)"[^}]*\}\s*$'
)


def commands(project: str = PROJECT) -> list[list[str]]:
    """The cheap gate: collect the tests (no run, no receipt), then the audit."""
    base = ["uv", "run", "--project", project, "blueprint"]
    # The test step runs from the project folder, as the consumer's own `just test` does (`[working-directory('backend')]`).
    return [
        [
            "uv",
            "run",
            "--directory",
            project,
            "blueprint",
            "gate",
            "test",
            "--receipts",
            ".consumer-smoke-receipts.json",
            "--",
            "-p",
            "no:cov",
            "--collect-only",
            "-q",
        ],
        [*base, "check", "--repo", "."],
    ]


def repoint(pyproject: Path, shelf: Path) -> int:
    """Rewrite each shelf git source in `pyproject` to a path source under `shelf`; the count rewritten."""
    lines: list[str] = []
    count = 0
    for line in pyproject.read_text(encoding="utf-8").splitlines():
        found = SHELF_SOURCE.match(line.strip())
        if found:
            count += 1
            lines.append(f'{found["name"]} = {{ path = "{shelf / found["sub"]}", editable = true }}')
        else:
            lines.append(line)
    pyproject.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return count


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=check, timeout=TIMEOUT)


def clean_env() -> dict[str, str]:
    """The shell's environment minus what would point uv or git at another project (a git hook's GIT_DIR, an active venv)."""
    drop = {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT"}
    return {k: v for k, v in os.environ.items() if k not in drop and not k.startswith("GIT_")}


def failing_rows(output: str) -> list[str]:
    """The lines of `output` that report a row `failing` or `not set up`: the audit prints pages of passing tables around them."""
    return [line.strip() for line in output.splitlines() if ROW_NOT_PASSING.search(line)]


def evidence(output: str) -> str:
    """What a failed command shows: its failing rows, else the tail of its output (a crash has no rows)."""
    rows = failing_rows(output)
    if rows:
        more = f"\n... and {len(rows) - ROWS_SHOWN} more rows" if len(rows) > ROWS_SHOWN else ""
        return "\n".join(rows[:ROWS_SHOWN]) + more
    return "\n".join(output.strip().splitlines()[-TAIL:])


def run_one(argv: list[str], cwd: Path) -> tuple[int, float, str]:
    """(exit code, seconds, its whole output): the audit prints pages, only a failure shows any, through `evidence`."""
    start = time.monotonic()
    try:
        done = subprocess.run(argv, cwd=cwd, env=clean_env(), capture_output=True, text=True, check=False, timeout=TIMEOUT)
        code, out = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        code, out = 124, "timed out"
    return code, time.monotonic() - start, out


def smoke(consumer: Path, shelf: Path, cmds: Sequence[list[str]], project: str = PROJECT) -> int:
    """0 when every command exits 0, else 1. The throwaway worktree is gone either way."""
    git(consumer, "fetch", "--quiet", "origin", check=False)  # best effort: offline, the last fetched origin/main is judged
    failed: list[tuple[list[str], str]] = []
    with tempfile.TemporaryDirectory(prefix="consumer-smoke-") as tmp:
        tree = Path(tmp) / "tree"
        git(consumer, "worktree", "add", "--detach", str(tree), "origin/main")
        try:
            count = repoint(tree / project / "pyproject.toml", shelf)
            sys.stdout.write(f"consumer-smoke: {consumer.name} origin/main, {count} shelf sources -> {shelf}\n")
            for argv in cmds:
                code, seconds, output = run_one(argv, tree)
                if code:
                    failed.append((argv, evidence(output)))
                    sys.stdout.write(f"consumer-smoke: FAILED {' '.join(argv)}\n{failed[-1][1]}\n")
                sys.stdout.write(f"consumer-smoke: exit {code} in {seconds:.0f}s: {' '.join(argv)}\n")
                sys.stdout.flush()
        finally:
            git(consumer, "worktree", "remove", "--force", str(tree), check=False)
            git(consumer, "worktree", "prune", check=False)
    if failed:  # the last lines name what failed (its rows are above, before the command's exit line)
        sys.stdout.write(f"consumer-smoke: {len(failed)} command(s) FAILED:\n")
        sys.stdout.writelines(f"consumer-smoke:   {' '.join(argv)}\n" for argv, _ in failed)
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--consumer", type=Path, help="the consumer repository (default: ~/Workspaces/a2kay)")
    args = parser.parse_args(argv)
    consumer = args.consumer or DEFAULT_CONSUMER
    if not (consumer / ".git").exists():
        sys.exit(f"consumer-smoke: {consumer} is not a git repository")
    return smoke(consumer.resolve(), SHELF, commands())


if __name__ == "__main__":
    sys.exit(main())
