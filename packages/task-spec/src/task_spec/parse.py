"""Read a tracker issue (a JSON object) into a Task: the body's ``## Section`` headings become the fields."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from task_spec.model import Task, Trust

if TYPE_CHECKING:
    from collections.abc import Mapping

_HEADING = re.compile(r"^##\s+(.+?)\s*$")
_BULLET = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
_DECISION = re.compile(r"^D\d+:")
_SECTIONS = {
    "why": "why",
    "touches": "touches",
    "acceptance criteria": "acceptance",
    "success criteria": "acceptance",
    "decisions": "decisions",
    "open questions": "open_questions",
}


def _split(body: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in body.splitlines():
        heading = _HEADING.match(line)
        if heading:
            key = _SECTIONS.get(heading.group(1).lower())
            current = sections.setdefault(key, []) if key else None
        elif current is not None:
            current.append(line)
    return sections


def _bullets(lines: list[str]) -> tuple[str, ...]:
    return tuple(m.group(1) for line in lines if (m := _BULLET.match(line)))


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def parse_task(issue: Mapping[str, object]) -> Task:
    body = _text(issue.get("description"))
    sections = _split(body)
    metadata = issue.get("metadata")
    trust = metadata.get("trust") if isinstance(metadata, dict) else None
    labels = issue.get("labels")
    return Task(
        id=_text(issue.get("id")),
        title=_text(issue.get("title")),
        why=" ".join(line.strip() for line in sections.get("why", []) if line.strip()),
        touches=tuple(b.replace("`", "") for b in _bullets(sections.get("touches", []))),
        acceptance=_bullets(sections.get("acceptance", [])),
        decisions=tuple(line.strip() for line in sections.get("decisions", []) if _DECISION.match(line.strip())),
        open_questions=_bullets(sections.get("open_questions", [])),
        trust=Trust.OWNED if trust == "owned" else Trust.PROPOSED,
        status=_text(issue.get("status")) or "open",
        labels=tuple(str(label) for label in labels) if isinstance(labels, list) else (),
        body=body,
    )
