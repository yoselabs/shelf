from __future__ import annotations

import posixpath
import shlex
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

from gate_runner.scope import member_folder

from blueprint import code_files, comment_ban, findings, gate_py, toolchain
from blueprint.model import toml_table
from blueprint.tools import codespell as codespell_tool
from blueprint.tools import ruff as ruff_tool
from blueprint.tools import uv as uv_tool

if TYPE_CHECKING:
    from collections.abc import Mapping


def workspace(folder: Path) -> bool:
    manifest = folder / uv_tool.PROJECT
    return manifest.is_file() and "workspace" in toml_table(tomllib.loads(manifest.read_text(encoding="utf-8")), "tool", uv_tool.TABLE)


def selected(folder: Path, env: Mapping[str, str]) -> str | None:
    invoked = env.get("GATE_INVOKED_FROM", "")
    return member_folder(folder, Path(invoked)) if invoked else None


def plan_for(plan: str, member: str | None) -> str:
    if member is None:
        return plan
    return "".join(line for line in plan.splitlines(keepends=True) if gate_py.under(line.partition("\t")[0], [member]))


def test_scope(folder: Path, env: Mapping[str, str], paths: list[str], *, whole: bool) -> tuple[str | None, dict[str, str]]:
    member = None if paths or whole else selected(folder, env)
    return member, {key: value for key, value in env.items() if key != "GATE_INVOKED_FROM"}


def test_arguments(member: str | None, args: str, floor: float | None) -> tuple[str, float | None]:
    if member is None or floor is None:
        return args, floor
    coverage = {"--cov", "--cov-append", "--cov-report=", "--cov-fail-under=0"}
    return shlex.join([*(word for word in shlex.split(args) if word not in coverage), "-p", "no:cov"]), None


def planner(command: list[str], member: str | None) -> list[str]:
    if member is not None and "--all" not in command:
        return [*command, "--all"]
    return command


def files(folder: Path, member: str) -> list[str] | None:
    found = gate_py.code(folder, code_files.PYTHON)
    return None if found is None else [path for path in found if gate_py.under(path, [member])]


def typecheck(folder: Path, member: str) -> int:
    targets = files(folder, member)
    if targets is None:
        sys.stderr.write("typecheck: git cannot list the files of this repository\n")
        return 2
    if not targets:
        sys.stdout.write("skipped typecheck: no Python file reached\n")
        return 0
    sys.stdout.write(f"gate-note: {len(targets)} files\n")
    top, prefix = gate_py.anchor(folder)
    read = [posixpath.normpath(f"{prefix}{path}") for path in targets]
    return findings.judge(top, findings.pyrefly(top, folder, targets, search_paths=gate_py.search_paths(folder)), read)


def format_(folder: Path, member: str) -> int:
    found = files(folder, member)
    if found is None:
        sys.stderr.write("format: git cannot list files; nothing touched\n")
        return 2
    targets = code_files.authored(found, folder)
    if not targets:
        return 0
    return gate_py.call_tool(
        [
            *toolchain.for_stack(uv_tool.LANGUAGE).argv(ruff_tool.CHECK.split()[0], folder),
            "format",
            "--extend-exclude",
            "*.md",
            "--no-force-exclude",
            *targets,
        ],
        folder,
    )


def _member_spelling(folder: Path, member: str, changed: list[str] | None) -> int:
    paths = gate_py.spell_paths(folder)
    found = gate_py.code(folder, code_files.PYTHON, code_files.SHELL, code_files.NODE) or []
    patterns = gate_py.skip_patterns(folder)
    roots = [path for path in paths or ["."] if gate_py.under(path, [member])]
    if any(gate_py.under(member, [path]) for path in paths or ["."]):
        roots.append(member)
    targets = [
        *roots,
        *(f for f in found if gate_py.under(f, [member]) and not gate_py.walked(f, paths) and not gate_py.skipped(f, patterns)),
    ]
    if changed is not None:
        targets = [
            f
            for f in changed
            if gate_py.under(f, [member]) and (f in set(found) or (gate_py.under(f, paths) and (paths or not f.startswith(".."))))
        ]
        targets = [f for f in targets if not gate_py.skipped(f, patterns)]
    if not targets:
        return 0
    return gate_py.call_tool([*toolchain.for_stack(uv_tool.LANGUAGE).argv(codespell_tool.NAME, folder), *targets], folder)


def lint(folder: Path, member: str, *, changed: bool) -> int:
    found = files(folder, member)
    if found is None:
        sys.stderr.write("lint: git cannot list the files of this repository\n")
        return 2
    targets = found
    picked = gate_py.changed(folder, [gate_py.everywhere(folder)], gate_py.LINT_CONFIGS, scope="changed") if changed else None
    if picked is not None:
        targets = [f for f in picked if gate_py.under(f, [member]) and f in set(found)]
    checked = gate_py.judged_ruff(folder, targets, only_these=True) if targets else 0
    laid_out = code_files.laid_out(targets, folder)
    formatted = (
        gate_py.call_tool(
            [
                *toolchain.for_stack(uv_tool.LANGUAGE).argv(ruff_tool.CHECK.split()[0], folder),
                "format",
                "--check",
                "--extend-exclude",
                "*.md",
                "--no-force-exclude",
                *laid_out,
            ],
            folder,
        )
        if laid_out
        else 0
    )
    spell_changed = gate_py.changed(folder, [gate_py.everywhere(folder)], gate_py.SPELL_CONFIGS, scope="changed") if changed else None
    spelled = _member_spelling(folder, member, spell_changed)
    top, prefix = gate_py.anchor(folder)
    comments = [path for path in comment_ban.code(top) if gate_py.under(path, [posixpath.normpath(f"{prefix}{member}")])]
    return checked or formatted or spelled or comment_ban.judge(top, comments)
