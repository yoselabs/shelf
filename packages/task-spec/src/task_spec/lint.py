"""The deterministic linter: a pure function from a Task to findings.

It cannot judge that a quote is genuine, a criterion meaningful or a number right; those stay with a reviewer.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from task_spec.model import Finding, Remedy

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from task_spec.model import Task

MAX_LINES = 60
_LIVE = frozenset({"open", "in_progress"})
_PARK = re.compile(r"^(park\w*|on-?hold|hold|wait(ing)?|later|someday|icebox|paused|blocked|deferred)$", re.IGNORECASE)
_VAGUE = re.compile(r"\b(works?|working|properly|correctly|as expected|good|nicely|appropriate(ly)?|etc|looks? right)\b", re.IGNORECASE)
_MACHINE_LOCAL = re.compile(r"(?<![\w.])(/Users/|/home/|~/|[A-Za-z]:\\)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SOURCE = re.compile(r"\(([^)]*\d{4}-\d{2}-\d{2}[^)]*)\)")
_QUOTE = re.compile(r'"[^"]+"')
_DECISION_FIX = 'record it as: D1: <what>. Owner: "<verbatim>" (<who>, <date>, <source>)'


def _is_absolute(path: str) -> bool:
    return path.startswith(("/", "~")) or bool(re.match(r"^[A-Za-z]:\\", path))


def _decision_gap(decision: str) -> str | None:
    if not _QUOTE.search(decision):
        return "no verbatim owner quote"
    if not _DATE.search(decision):
        return "no date"
    source = _SOURCE.search(decision)
    if source is None or not [part for part in re.split(r"[,;]", _DATE.sub("", source.group(1))) if part.strip()]:
        return "no source next to the date"
    return None


def _sections(task: Task) -> Iterator[tuple[str, str, str]]:
    for name, present in (("Why", task.why), ("Touches", task.touches), ("Acceptance Criteria", task.acceptance)):
        if not present:
            yield "section-missing", f"no `## {name}` section", f"add `## {name}` (see `task-spec template feature`)"


def _touches(task: Task, exists: Callable[[str], bool]) -> Iterator[tuple[str, str, str]]:
    for entry in task.touches:
        path = entry.split(" ")[0]
        if _is_absolute(path):
            yield "machine-local-path", f"Touches names a machine-local path: {path}", "rewrite it as a repo-relative path"
        elif "(new)" not in entry and not exists(path):
            yield "touches-path-missing", f"{path} does not exist", f"correct the path, or mark it new: `{path} (new)`"


def _machine_local(task: Task) -> Iterator[tuple[str, str, str]]:
    hit = _MACHINE_LOCAL.search(task.body)
    if hit and not any(_is_absolute(entry.split(" ")[0]) for entry in task.touches):
        yield "machine-local-path", f"the body names a machine-local path ({hit.group(1)}...)", "rewrite it as a repo-relative path"


def _decisions(task: Task) -> Iterator[tuple[str, str, str]]:
    if not task.decisions:
        yield "decision-quote", "no `D<n>:` line in Decisions", _DECISION_FIX
    for decision in task.decisions:
        if gap := _decision_gap(decision):
            yield "decision-quote", f"{decision.split(':', 1)[0]}: {gap}", "add the verbatim quote, date and source, or drop the line"


def _acceptance(task: Task) -> Iterator[tuple[str, str, str]]:
    for entry in task.acceptance:
        if "`" not in entry:
            yield "acceptance-command", f"no command in: {entry}", "write it as a `command` plus its expected result"
        if word := _VAGUE.search(entry):
            yield "acceptance-vague", f"vague word '{word.group(1)}' in: {entry}", "replace it with an observable result"


def _parked(task: Task) -> Iterator[tuple[str, str, str]]:
    if task.status in _LIVE:
        for label in task.labels:
            if _PARK.match(label):
                yield (
                    "park-label",
                    f"label '{label}' parks an open task",
                    "drop it; use `bd defer <id> --reason <trigger>` or `--status blocked`",
                )


def _size(task: Task) -> Iterator[tuple[str, str, str]]:
    if task.open_questions:
        yield (
            "open-questions",
            f"{len(task.open_questions)} open question(s) unanswered",
            "answer each into a Decisions line, then empty the section",
        )
    if task.body.count("\n") + 1 > MAX_LINES:
        yield "size", f"body is over {MAX_LINES} lines", f"move the long spec to docs/tasks/{task.id}/spec.md and link it"


_REMEDY = {
    "decision-quote": Remedy.OWNER,
    "open-questions": Remedy.OWNER,
    "park-label": Remedy.MECHANICAL,
}


def lint(task: Task, repo: str, exists: Callable[[str], bool]) -> list[Finding]:
    """Findings for one task. ``exists`` answers whether a repo-relative path is on disk."""
    rules = (_sections(task), _touches(task, exists), _machine_local(task), _decisions(task), _acceptance(task), _parked(task), _size(task))
    return [
        Finding(task=task.id, repo=repo, rule=rule, remedy=_REMEDY.get(rule, Remedy.AGENT), why=why, fix=fix)
        for found in rules
        for rule, why, fix in found
    ]
