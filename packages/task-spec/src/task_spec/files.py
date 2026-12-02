"""Linked-file rules: pure functions over the set of paths the default branch holds.

Long specs live in ``docs/tasks/<task-id>/``, decisions in ``docs/adr/``; the task links them and they must be committed.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from task_spec.model import Finding, Remedy

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator

    from task_spec.model import Task

TASKS_DIR = "docs/tasks/"
_LINK = re.compile(r"docs/(?:tasks|adr)/[\w./-]*[\w/-]")
_EVIDENCE = re.compile(r"((^|/)evidence[^/]*(/|$)|\.log$)", re.IGNORECASE)


def _folder(path: str) -> str | None:
    """The task id a ``docs/tasks/<id>/...`` path belongs to."""
    if not path.startswith(TASKS_DIR):
        return None
    parts = path[len(TASKS_DIR) :].split("/")
    return parts[0] if len(parts) > 1 else None


def _checks(task: Task, tracked: Collection[str]) -> Iterator[tuple[str, Remedy, str, str]]:
    links = sorted(set(_LINK.findall(task.body)))
    for link in links:
        if (owner := _folder(link)) and owner != task.id:
            yield (
                "linked-folder-id",
                Remedy.AGENT,
                f"links {link}, a folder of task {owner}",
                f"move it to {TASKS_DIR}{task.id}/ or link the right file",
            )
        elif link not in tracked:
            yield (
                "linked-file-untracked",
                Remedy.AGENT,
                f"{link} is not on the default branch",
                "commit it to the default branch, or drop the link",
            )
    own = f"{TASKS_DIR}{task.id}/"
    mine = sorted(path for path in tracked if path.startswith(own))
    if mine and not any(link.startswith(own) for link in links):
        yield (
            "folder-unlinked",
            Remedy.MECHANICAL,
            f"{own} is committed but the task does not link it",
            f"add a link to {mine[0]} in the body",
        )
    for path in mine:
        if _EVIDENCE.search(path):
            yield (
                "evidence-committed",
                Remedy.AGENT,
                f"{path} is evidence, not a spec",
                "remove it from git; keep evidence short in the task",
            )


def lint_files(task: Task, repo: str, tracked: Collection[str]) -> list[Finding]:
    """Findings about the files one task links or owns; ``tracked`` is what the default branch holds."""
    return [
        Finding(task=task.id, repo=repo, rule=rule, remedy=remedy, why=why, fix=fix) for rule, remedy, why, fix in _checks(task, tracked)
    ]


def lint_orphans(repo: str, tracked: Collection[str], task_ids: Collection[str]) -> list[Finding]:
    """A ``docs/tasks/<id>/`` folder on the default branch whose task does not exist, closed ones counted as existing."""
    folders = sorted({folder for path in tracked if (folder := _folder(path))} - set(task_ids))
    return [
        Finding(
            task=folder,
            repo=repo,
            rule="orphan-task-folder",
            remedy=Remedy.OWNER,
            why=f"{TASKS_DIR}{folder}/ has no task",
            fix="file the task it belongs to, or delete the folder",
        )
        for folder in folders
    ]
