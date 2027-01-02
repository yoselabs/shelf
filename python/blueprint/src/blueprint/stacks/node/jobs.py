from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import stream_proc

from blueprint import code_files
from blueprint.engine import ownership
from blueprint.model_walk import walk_cache
from blueprint.stacks.node.design_rules.node_sources import is_config
from blueprint.stacks.node.job_configs import knip_config
from blueprint.stacks.node.part_scope import configured_parts, part_at
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.vite_graph import public_directories

if TYPE_CHECKING:
    import subprocess
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.engine.ownership import Part
    from blueprint.stacks.node.settings import NodeSettings


@dataclass(frozen=True)
class JobResult:
    state: str
    issues: tuple[tuple[str, str], ...] = ()
    failed: str = ""


def _execute_node_job(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return stream_proc.completed_text(argv, cwd=cwd, capture_output=True, check=False, timeout=3600)


def _architecture_inputs(repo: Path, base: Path) -> list[str]:
    files = code_files.listed(repo, code_files.NODE)
    if files is None:
        message = "architecture: git cannot list the files of this repository"
        raise ValueError(message)
    assets = public_directories(repo)
    return [
        str(repo / file)
        for file in code_files.authored(files, repo)
        if (repo / file).is_relative_to(base)
        and not is_config(file)
        and not any((repo / file).resolve().is_relative_to(folder) for folder in assets)
    ]


def _node_job_issues(job: str, text: str) -> list[tuple[str, str, bool]]:
    data = json.loads(text)
    if job == "architecture":
        return [
            (issue["from"], json.dumps(issue), issue.get("rule", {}).get("severity", "error") == "error")
            for issue in data["summary"]["violations"]
        ]
    return [
        (issue["file"], f"{kind}: {json.dumps(values)}", True)
        for issue in data["issues"]
        for kind, values in issue.items()
        if kind not in {"file", "owners"} and values
    ]


def _node_job_result(
    repo: Path, part: Part, parts: tuple[Part, ...], output: tuple[str, Path, subprocess.CompletedProcess[str]]
) -> JobResult:
    job, cwd, done = output
    if done.returncode and done.stderr:
        return JobResult("failed", failed=done.stderr)
    try:
        issues = _node_job_issues(job, done.stdout)
    except (ValueError, KeyError, TypeError, AttributeError):
        return JobResult("failed", failed=done.stderr or done.stdout or f"exit {done.returncode}")
    if done.returncode and not issues:
        return JobResult("failed", failed=done.stderr or f"exit {done.returncode}: tool failed without findings")
    indexed = {candidate.folder: candidate for candidate in parts}
    selected: list[tuple[str, str]] = []
    failed = False
    for name, message, blocking in issues:
        path = (cwd / name).resolve().relative_to(repo.resolve()).as_posix()
        if ownership.owner_from(path, indexed.get) == part:
            selected.append((path, message))
            failed |= blocking
    return JobResult("failed" if failed else "passed", tuple(selected))


def run_job(
    repo: Path,
    part: Part,
    job: str,
    settings: NodeSettings,
    *,
    execute: Callable[[list[str], Path], subprocess.CompletedProcess[str]] = _execute_node_job,
) -> JobResult:
    if job not in {"architecture", "unused code"}:
        message = f"unknown Node job: {job}"
        raise ValueError(message)
    config = settings.configs.get(job)
    if config is None:
        return JobResult("missing", failed=f"{part.folder}: missing {job} configuration")
    with walk_cache():
        parts = configured_parts(repo)
        parts = parts if part in parts else (*parts, part)
        base = repo / (part.workspace or part.folder)
        try:
            if job == "architecture":
                cwd = repo / config.base
                argv = [
                    "pnpm",
                    "exec",
                    "depcruise",
                    *_architecture_inputs(repo, base),
                    "--config",
                    str(repo / config.path),
                    "--output-type",
                    "json",
                ]
                return _node_job_result(repo, part, parts, (job, cwd, execute(argv, cwd)))
            with knip_config(repo, part, parts) as written:
                argv = ["pnpm", "exec", "knip", "--config", written, "--reporter", "json", "--no-progress"]
                return _node_job_result(repo, part, parts, (job, base, execute(argv, base)))
        except (OSError, ValueError) as error:
            return JobResult("failed", failed=str(error))


def run_folder(repo: Path, folder: Path, job: str) -> int:
    with walk_cache():
        part = part_at(repo, folder.relative_to(repo).as_posix())
        result = run_job(repo, part, job, resolve_settings(repo, part))
    for path, message in result.issues:
        sys.stdout.write(f"{path}: {message}\n")
    if result.failed:
        sys.stderr.write(f"{result.failed}\n")
    return int(result.state != "passed")
