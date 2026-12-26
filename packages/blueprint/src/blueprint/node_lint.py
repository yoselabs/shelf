from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import approvals, code_files, comment_ban, findings, node_gate
from blueprint.floor import javascript
from blueprint.floor.judge import paths
from blueprint.tools import floor_biome, floor_tsc

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

_TIMEOUT = 3600.0
_NOT_RUN = 2


def _report(
    tool: str, repo: Path, folder: Path, argv: list[str], parse: Callable[[str], list[tuple[str, str, int, str]]]
) -> findings.Found:
    try:
        done = subprocess.run(
            argv, cwd=folder, capture_output=True, text=True, errors="replace", check=False, timeout=_TIMEOUT
        )  # lossy-ok: display
    except FileNotFoundError:
        return findings.Found(tool, {}, failed=f"{argv[0]} is not installed -- run just tools")

    def items(out: str) -> list[tuple[str, str, int, str]]:
        found = parse(out)
        if done.returncode and not found:
            message = "the tool failed and named no finding"
            raise ValueError(message)
        return found

    return findings.read_report(tool, repo, folder, done, items)


def biome(repo: Path, folder: Path, command: Sequence[str], targets: Sequence[str]) -> findings.Found:
    return _report(floor_biome.NAME, repo, folder, [*command, *floor_biome.CHECK, *targets], floor_biome.rows)


def tsc(repo: Path, folder: Path) -> findings.Found:
    return _report(floor_tsc.NAME, repo, folder, [*node_gate.RUN.split(), floor_tsc.NAME, *floor_tsc.CHECK], floor_tsc.rows)


def folder_biome(repo: Path, folder: Path) -> findings.Found:
    return biome(repo, folder, [*node_gate.RUN.split(), floor_biome.NAME], ["."])


def under_folder(repo: Path, folder: Path) -> list[str]:
    rel = folder.resolve().relative_to(repo.resolve()).as_posix()
    return [p for p in paths(repo) if rel == "." or p.startswith(f"{rel}/")]


def floor_and_comments(repo: Path, files: Sequence[str]) -> int:
    problems = javascript.problems(repo, approvals.local_today())
    for line in problems:
        sys.stdout.write(f"rule-floor: {line}\n")
    listed = set(code_files.listed(repo, code_files.NODE) or ())
    banned = comment_ban.judge(repo, [f for f in files if f in listed])
    return max(1 if problems else 0, banned)


def lint(repo: Path, folder: Path) -> int:
    files = under_folder(repo, folder)
    floor_code = floor_and_comments(repo, files)
    return max(floor_code, findings.judge(repo, folder_biome(repo, folder), files))


def types(repo: Path, folder: Path) -> int:
    return findings.judge(repo, tsc(repo, folder), under_folder(repo, folder))


_STEPS: dict[str, Callable[[Path, Path], int]] = {"lint": lint, "types": types}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="blueprint.node_lint")
    parser.add_argument("step", choices=sorted(_STEPS))
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--folder", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        return _STEPS[args.step](args.repo.resolve(), args.folder.resolve())
    except ValueError as exc:
        sys.stderr.write(f"{args.step}: {exc}\n")
        return _NOT_RUN


if __name__ == "__main__":
    sys.exit(main())
