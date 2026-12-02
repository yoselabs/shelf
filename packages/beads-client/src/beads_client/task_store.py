"""``BdTaskStore``: the task-spec ``TaskStore`` port over the bd verbs. The only place a task becomes a bead.

A task is one bd issue. Its fields live in the description as ``## Why``, ``## Touches``, ``## Acceptance Criteria``,
``## Decisions`` and ``## Open questions`` sections; ``trust`` is the metadata key ``trust`` (absent means proposed, an
unknown value is malformed, so a misspelt trust never reads as owned). Any other section of the description is kept on a
replace. A list item is one line; ``save`` refuses one that is not.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from task_spec import Task, Trust

from beads_client.errors import malformed
from beads_client.records import NewBead

if TYPE_CHECKING:
    from collections.abc import Iterable

    from beads_client.client import Bd
    from beads_client.records import Bead

__all__ = ["BdTaskStore"]

_HEADING = re.compile(r"^##\s*(.+?)\s*$")
_WHY, _TOUCHES, _ACCEPTANCE, _DECISIONS, _QUESTIONS = "Why", "Touches", "Acceptance Criteria", "Decisions", "Open questions"
_OWNED_SECTIONS = (_WHY, _TOUCHES, _ACCEPTANCE, _DECISIONS, _QUESTIONS)
_OWNED_LOWER = {name.lower() for name in _OWNED_SECTIONS}
_TRUST_KEY = "trust"


def _sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """The text before the first heading, then each ``(heading, body)`` in order."""
    preamble: list[str] = []
    found: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        match = _HEADING.match(line)
        if match:
            found.append((match.group(1), []))
        elif found:
            found[-1][1].append(line)
        else:
            preamble.append(line)
    return "\n".join(preamble).strip(), [(heading, "\n".join(body).strip()) for heading, body in found]


def _items(body: str) -> tuple[str, ...]:
    lines = (raw.strip().removeprefix("- ").strip() for raw in body.splitlines())
    return tuple(line for line in lines if line)


def _paths(body: str) -> tuple[str, ...]:
    return tuple(item[1:-1] if len(item) > 1 and item.startswith("`") and item.endswith("`") else item for item in _items(body))


def _one_line(name: str, item: str) -> str:
    if "\n" in item or "\r" in item:
        msg = f"a {name} item must be one line: {item!r}"
        raise ValueError(msg)
    return item


def _item_lines(name: str, items: Iterable[str]) -> str:
    return "\n".join(f"- {_one_line(name, item)}" for item in items)


def _path_lines(items: Iterable[str]) -> str:
    lines: list[str] = []
    for item in items:
        if "`" in _one_line("touches", item):
            msg = f"a touches item must not contain a backtick: {item!r}"
            raise ValueError(msg)
        lines.append(f"- `{item}`")
    return "\n".join(lines)


def _render(task: Task, kept_preamble: str, kept: list[tuple[str, str]]) -> str:
    if any(_HEADING.match(line) for line in task.why.splitlines()):
        msg = "a why must not contain a section heading"
        raise ValueError(msg)
    owned = (
        (_WHY, task.why.strip()),
        (_TOUCHES, _path_lines(task.touches)),
        (_ACCEPTANCE, _item_lines("acceptance", task.acceptance)),
        (_DECISIONS, _item_lines("decisions", task.decisions)),
        (_QUESTIONS, _item_lines("open questions", task.open_questions)),
    )
    parts = [kept_preamble] if kept_preamble else []
    parts += [f"## {name}\n{body}" for name, body in owned if body]
    parts += [f"## {heading}\n{body}" if body else f"## {heading}" for heading, body in kept]
    return "\n\n".join(parts) + "\n"


class BdTaskStore:
    """``TaskStore`` over one ``Bd``. Failures raise ``BdError``; only an absent issue reads as ``None``."""

    def __init__(self, bd: Bd) -> None:
        self._bd = bd

    def get(self, task_id: str) -> Task | None:
        bead = self._bd.show(task_id)
        return None if bead is None else self._task(bead)

    def all(self) -> list[Task]:
        return [self._task(bead) for bead in self._bd.find(include_closed=True)]

    def save(self, task: Task) -> None:
        existing = self._bd.show(task.id)
        if existing is None:
            self._bd.create(NewBead(title=task.title, id=task.id, description=_render(task, "", [])))
            self._bd.update(task.id, set_metadata={_TRUST_KEY: task.trust.value}, status=None if task.status == "open" else task.status)
            return
        preamble, sections = _sections(existing.description)
        kept = [(heading, body) for heading, body in sections if heading.lower() not in _OWNED_LOWER]
        self._bd.update(
            task.id,
            title=task.title,
            description=_render(task, preamble, kept),
            set_metadata={_TRUST_KEY: task.trust.value},
            status=task.status,
        )

    @staticmethod
    def _task(bead: Bead) -> Task:
        _, sections = _sections(bead.description)
        body = {heading.lower(): text for heading, text in sections}
        raw_trust = bead.metadata.get(_TRUST_KEY, Trust.PROPOSED.value)
        try:
            trust = Trust(raw_trust)
        except ValueError:
            msg = f"task {bead.id!r} has unknown trust {raw_trust!r}"
            raise malformed(msg) from None
        return Task(
            id=bead.id,
            title=bead.title,
            why=body.get(_WHY.lower(), ""),
            touches=_paths(body.get(_TOUCHES.lower(), "")),
            acceptance=_items(body.get(_ACCEPTANCE.lower(), "")),
            decisions=_items(body.get(_DECISIONS.lower(), "")),
            open_questions=_items(body.get(_QUESTIONS.lower(), "")),
            trust=trust,
            status=bead.status or "open",
        )
