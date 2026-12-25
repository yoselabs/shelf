"""`task-spec lint one ID | lint scan [--all-repos] | template KIND | queue [--all-repos]`; `--json` on the verbs that list."""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from verb_cli import POSITIONAL, VerbCli

from task_spec.bd import discover_repos, fetch_ids, fetch_live, fetch_one, find_repo, run_bd
from task_spec.files import lint_files, lint_orphans
from task_spec.git import tracked_files
from task_spec.lint import lint
from task_spec.model import Trust
from task_spec.template import template as template_body

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from task_spec.model import Finding, Task


def _exists(root: Path) -> Callable[[str], bool]:
    def exists(path: str) -> bool:
        return (root / path).exists() or ("*" in path and bool(sorted(root.glob(path))))

    return exists


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    lines = (headers, *rows)
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(line, widths, strict=True)).rstrip() for line in lines) + "\n"


def _emit_findings(findings: Sequence[Finding], *, as_json: bool) -> None:
    if as_json:
        rows = [dataclasses.asdict(f) | {"remedy": f.remedy.value} for f in findings]
        sys.stdout.write(json.dumps(rows, indent=2) + "\n")
    elif findings:
        sys.stdout.write(
            _table(("task", "repo", "rule", "remedy", "fix"), [[f.task, f.repo, f.rule, f.remedy.value, f.fix] for f in findings])
        )


class _Cli:
    """The verbs, with the tracker command, the working directory and the workspaces folder injected."""

    def __init__(
        self, runner: Callable[[Sequence[str], Path], str], cwd: Path, workspaces: Path, tracked: Callable[[Path], frozenset[str]]
    ) -> None:
        self.runner = runner
        self.tracked = tracked
        self.cwd = cwd
        self.workspaces = workspaces

    def _live(self, *, all_repos: bool) -> tuple[list[tuple[Path, Task]], bool]:
        repos = discover_repos(self.workspaces) if all_repos else [find_repo(self.cwd)]
        tasks: list[tuple[Path, Task]] = []
        failed = False
        for repo in repos:
            try:
                tasks.extend((repo, task) for task in fetch_live(self.runner, repo))
            except (RuntimeError, ValueError) as error:
                sys.stderr.write(f"{repo.name}: {error}\n")
                failed = True
        return tasks, failed

    def _findings(self, task: Task, repo: Path) -> list[Finding]:
        return [*lint(task, repo.name, _exists(repo)), *lint_files(task, repo.name, self.tracked(repo))]

    def _orphans(self, repos: set[Path]) -> list[Finding]:
        found: list[Finding] = []
        for repo in sorted(repos):
            try:
                found += lint_orphans(repo.name, self.tracked(repo), fetch_ids(self.runner, repo))
            except (RuntimeError, ValueError) as error:
                sys.stderr.write(f"{repo.name}: {error}\n")
        return found

    def lint(
        self,
        mode: Annotated[Literal["one", "scan"], POSITIONAL],
        task: Annotated[str | None, POSITIONAL] = None,
        *,
        all_repos: bool = False,
        json_: bool = False,
    ) -> int:
        """Report findings with the remedy and the fix of each; exit 1 when there are any.

        `lint one ID` checks one task in the repo of the current directory.
        `lint scan` checks every task that is not closed; `--all-repos` covers every main checkout under ~/Workspaces.
        """
        if mode == "one":
            return self._one(task, as_json=json_)
        tasks, failed = self._live(all_repos=all_repos)
        findings = [f for repo, each in tasks for f in self._findings(each, repo)]
        findings += self._orphans({repo for repo, _ in tasks})
        _emit_findings(findings, as_json=json_)
        return 2 if failed else int(bool(findings))

    def _one(self, task_id: str | None, *, as_json: bool) -> int:
        repo = find_repo(self.cwd)
        task = fetch_one(self.runner, task_id, repo) if task_id else None
        if task is None:
            sys.stderr.write(f"no task {task_id} in {repo.name}\n")
            return 2
        findings = self._findings(task, repo)
        _emit_findings(findings, as_json=as_json)
        return int(bool(findings))

    def queue(self, *, all_repos: bool = False, json_: bool = False) -> int:
        """List the proposed tasks waiting for the owner, each with its finding count."""
        tasks, failed = self._live(all_repos=all_repos)
        rows = [
            {"repo": repo.name, "task": task.id, "title": task.title, "findings": len(self._findings(task, repo))}
            for repo, task in tasks
            if task.trust is Trust.PROPOSED
        ]
        if json_:
            sys.stdout.write(json.dumps(rows, indent=2) + "\n")
        elif rows:
            cells = [[r["repo"], r["task"], str(r["findings"]), r["title"]] for r in rows]
            sys.stdout.write(_table(("repo", "task", "findings", "title"), cells))
        return 2 if failed else 0


def template(kind: Annotated[Literal["feature", "bug"], POSITIONAL]) -> int:
    """Print a task body to fill in; once filled it passes `lint one`."""
    sys.stdout.write(template_body(kind))
    return 0


_DOCS = {
    "lint": (
        "Report findings with the remedy and the fix of each; exit 1 when there are any.\n\n`lint one ID` checks one "
        "task in the repo of the current directory.\n`lint scan` checks every task that is not closed; `--all-repos` "
        "covers every main checkout under ~/Workspaces."
    ),
    "template": "Print a task body to fill in; once filled it passes `lint one`.",
    "queue": "List the proposed tasks waiting for the owner, each with its finding count.",
}


def build_cli(
    runner: Callable[[Sequence[str], Path], str] = run_bd,
    cwd: Path | None = None,
    workspaces: Path | None = None,
    tracked: Callable[[Path], frozenset[str]] = tracked_files,
) -> VerbCli:
    cli = _Cli(runner, cwd or Path.cwd(), workspaces or Path.home() / "Workspaces", tracked)
    return VerbCli({"lint": cli.lint, "template": template, "queue": cli.queue}, docs=_DOCS)


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: Callable[[Sequence[str], Path], str] = run_bd,
    cwd: Path | None = None,
    workspaces: Path | None = None,
    tracked: Callable[[Path], frozenset[str]] = tracked_files,
) -> int:
    return build_cli(runner, cwd, workspaces, tracked).parse(argv, prog="task-spec").exit_code()


def run() -> None:
    sys.exit(main())
