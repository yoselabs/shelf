#!/usr/bin/env python3
"""Run a real consumer's gate against THIS shelf tree, before a blueprint tag.

`corpus-diff` compares rendered files only, so an engine break that still renders passes it. This makes a throwaway git worktree of the
consumer's `origin/main` (its own checkout is never touched), applies the shelf's rename map there (a renamed package gets its new name
and the consumer's imports are rewritten, as its upgrade would; no shim ships), repoints every shelf source of its `backend/pyproject.toml`
at this working tree, and runs the cheap gate there: `blueprint gate test` collecting only, then the bare `blueprint` report. One line per
command with exit code and seconds; non-zero when any command exits non-zero. The worktree is removed afterwards. Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, override

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.workspace import package_path, repository

if TYPE_CHECKING:
    from collections.abc import Sequence

SHELF = repository(Path(__file__).resolve().parents[2])
DEFAULT_CONSUMER = Path.home() / "Workspaces" / "a2kay"
PROJECT = "backend"
TAIL = 25
ROWS_SHOWN = 60
ROW_NOT_PASSING = re.compile(r"\b(?:failing|not set up)\b")
TIMEOUT = 1800.0
DIFF_LINE = re.compile(r"^\s*[+-]")
CONSUMER_FINDING = re.compile(r"^(?:blueprint: unit .*matches nothing|Next: .*)$", re.MULTILINE)
SHELF_SOURCE = re.compile(
    r'^(?P<name>[\w.-]+)\s*=\s*\{\s*git\s*=\s*"[^"]*/shelf(?:\.git)?"\s*,\s*subdirectory\s*=\s*"(?P<sub>[^"]+)"[^}]*\}\s*$'
)
RENAME_MAP = Path("src/blueprint/shelf_sources.toml")
SKIPPED_DIRS = {"node_modules", "__pycache__"}


class RenameError(Exception):
    pass


@dataclass(frozen=True)
class Rename:
    old: str
    new: str
    imports: tuple[str, str] | None = None


def rename_map(shelf: Path) -> list[Rename]:
    table = tomllib.loads((package_path(shelf, "blueprint") / RENAME_MAP).read_text(encoding="utf-8"))
    moved = table.get("renamed_imports", {})
    return [Rename(old, new, (moved[old]["old"], moved[old]["new"]) if old in moved else None) for old, new in table["renamed"].items()]


def module_names(shelf: Path, package: str, module: str) -> set[str]:
    base = package_path(shelf, package) / "src" / Path(*module.split("."))
    source = base.with_suffix(".py") if base.with_suffix(".py").is_file() else base / "__init__.py"
    if not source.is_file():
        message = f"module {module} not found under {package_path(shelf, package)}"
        raise RenameError(message)
    names: set[str] = set()
    for node in ast.parse(source.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign | ast.AnnAssign):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names.update(t.id for t in targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.Import | ast.ImportFrom):
            names.update((a.asname or a.name).split(".")[0] for a in node.names)
    return names


def rewrite_imports(text: str, old_module: str, new_module: str, exports: set[str]) -> tuple[str, set[str]]:
    old = re.escape(old_module)
    missing: set[str] = set()

    def from_import(found: re.Match[str]) -> str:
        listed = re.sub(r"#[^\n]*", "", found["names"]).replace("(", "").replace(")", "")
        missing.update(n for n in (p.split()[0] for p in listed.split(",") if p.strip()) if n not in exports)
        return f"{found['lead']}from {new_module} import {found['names']}"

    text = re.sub(rf"(?P<lead>^[ \t]*)from {old} import (?P<names>\([^)]*\)|[^\n]+)", from_import, text, flags=re.MULTILINE)
    text = re.sub(
        rf"^(?P<lead>[ \t]*)import {old}(?P<alias> as \w+)?[ \t]*$",
        lambda f: f"{f['lead']}import {new_module}{f['alias'] or f' as {old_module}'}",
        text,
        flags=re.MULTILINE,
    )
    missing.update(a for a in re.findall(rf"\b{old}\.(\w+)", text) if a not in exports)
    return text, missing


def rewrite_tree(root: Path, old_module: str, new_module: str, exports: set[str]) -> None:
    gaps: dict[Path, set[str]] = {}
    for path in sorted(root.rglob("*.py")):
        if any(part.startswith(".") or part in SKIPPED_DIRS for part in path.relative_to(root).parts):
            continue
        before = path.read_text(encoding="utf-8")
        after, missing = rewrite_imports(before, old_module, new_module, exports)
        if missing:
            gaps[path.relative_to(root)] = missing
        elif after != before:
            path.write_text(after, encoding="utf-8")
    if gaps:
        lines = "".join(f"\n  {file}: {', '.join(sorted(names))}" for file, names in gaps.items())
        message = f"{new_module} (was {old_module}) lacks names the consumer imports:{lines}"
        raise RenameError(message)


def apply_renames(tree: Path, project: str, shelf: Path) -> list[Rename]:
    pyproject = tree / project / "pyproject.toml"
    applied: list[Rename] = []
    for rename in rename_map(shelf):
        pattern = re.compile(rf"(?<![\w.-]){re.escape(rename.old)}(?![\w.-])")
        text = pyproject.read_text(encoding="utf-8")
        if not pattern.search(text):
            continue
        pyproject.write_text(pattern.sub(rename.new, text), encoding="utf-8")
        applied.append(rename)
        if rename.imports:
            old_module, new_module = rename.imports
            rewrite_tree(tree / project, old_module, new_module, module_names(shelf, rename.new, new_module))
    return applied


def commands(project: str = PROJECT) -> list[list[str]]:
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
    ]


def audit_commands(project: str = PROJECT) -> list[list[str]]:
    return [["uv", "run", "--no-sync", "--project", project, "blueprint", "--repo", "."]]


def is_consumer_finding(output: str) -> bool:
    return bool(CONSUMER_FINDING.search(output)) and "Traceback" not in output and not failing_rows(output)


def repoint(pyproject: Path, shelf: Path) -> int:
    lines: list[str] = []
    count = 0
    for line in pyproject.read_text(encoding="utf-8").splitlines():
        found = SHELF_SOURCE.match(line.strip())
        if found:
            count += 1
            lines.append(f'{found["name"]} = {{ path = "{package_path(shelf, found["name"])}", editable = true }}')
        else:
            lines.append(line)
    pyproject.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return count


class GitError(subprocess.CalledProcessError):
    @override
    def __str__(self) -> str:
        said = (self.stderr or "").strip() or "nothing"
        return f"`{' '.join(map(str, self.cmd))}` exit {self.returncode}; git said: {said}"


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False, timeout=TIMEOUT)
    if check and done.returncode:
        raise GitError(done.returncode, done.args, done.stdout, done.stderr)
    return done


def clean_env() -> dict[str, str]:
    drop = {"VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "UV_PROJECT"}
    return {k: v for k, v in os.environ.items() if k not in drop and not k.startswith("GIT_")}


def failing_rows(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines() if ROW_NOT_PASSING.search(line) and not DIFF_LINE.match(line)]


def evidence(output: str) -> str:
    rows = failing_rows(output)
    if rows:
        more = f"\n... and {len(rows) - ROWS_SHOWN} more rows" if len(rows) > ROWS_SHOWN else ""
        return "\n".join(rows[:ROWS_SHOWN]) + more
    return "\n".join(output.strip().splitlines()[-TAIL:])


def run_one(argv: list[str], cwd: Path) -> tuple[int, float, str]:
    start = time.monotonic()
    try:
        done = subprocess.run(argv, cwd=cwd, env=clean_env(), capture_output=True, text=True, check=False, timeout=TIMEOUT)
        code, out = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired:
        code, out = 124, "timed out"
    return code, time.monotonic() - start, out


def run_all(cmds: Sequence[list[str]], tree: Path, failed: list[tuple[list[str], str]]) -> list[list[str]]:
    findings: list[list[str]] = []
    for argv in cmds:
        code, seconds, output = run_one(argv, tree)
        if code and is_consumer_finding(output):
            findings.append(argv)
            sys.stdout.write(f"consumer-smoke: FINDING (the consumer's own declaration, not an engine break) {' '.join(argv)}\n")
            sys.stdout.write("\n".join(CONSUMER_FINDING.findall(output)) + "\n")
        elif code:
            failed.append((argv, evidence(output)))
            sys.stdout.write(f"consumer-smoke: FAILED {' '.join(argv)}\n{failed[-1][1]}\n")
        sys.stdout.write(f"consumer-smoke: exit {code} in {seconds:.0f}s: {' '.join(argv)}\n")
        sys.stdout.flush()
    return findings


def smoke(consumer: Path, shelf: Path, cmds: Sequence[list[str]], project: str = PROJECT, audit: Sequence[list[str]] = ()) -> int:
    git(consumer, "fetch", "--quiet", "origin", check=False)
    failed: list[tuple[list[str], str]] = []
    with tempfile.TemporaryDirectory(prefix="consumer-smoke-") as tmp:
        tree = Path(tmp) / "tree"
        git(consumer, "worktree", "add", "--detach", str(tree), "origin/main")
        try:
            original = (tree / project / "pyproject.toml").read_text(encoding="utf-8")
            try:
                applied = apply_renames(tree, project, shelf)
            except RenameError as error:
                sys.stdout.write(f"consumer-smoke: FAILED rename map: {error}\n")
                return 1
            for r in applied:
                imports = f", imports {r.imports[0]} -> {r.imports[1]}" if r.imports else ""
                sys.stdout.write(f"consumer-smoke: renamed {r.old} -> {r.new}{imports}\n")
            count = repoint(tree / project / "pyproject.toml", shelf)
            sys.stdout.write(f"consumer-smoke: {consumer.name} origin/main, {count} shelf sources -> {shelf}\n")
            findings = run_all(cmds, tree, failed)
            (tree / project / "pyproject.toml").write_text(original, encoding="utf-8")
            findings += run_all(audit, tree, failed)
        finally:
            git(consumer, "worktree", "remove", "--force", str(tree), check=False)
            git(consumer, "worktree", "prune", check=False)
    if findings:
        sys.stdout.write(f"consumer-smoke: {len(findings)} consumer finding(s), to fix in the consumer:\n")
        sys.stdout.writelines(f"consumer-smoke:   {' '.join(argv)}\n" for argv in findings)
    if failed:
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
    return smoke(consumer.resolve(), SHELF, commands(), audit=audit_commands())


if __name__ == "__main__":
    sys.exit(main())
