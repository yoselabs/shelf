"""Versioned copies of the shelf's agent-doc templates (shelf-ycd).

A copied template starts with a marker line naming the template and the digest of the text it was copied from, and ends
with an additions marker: what the repo writes below it survives every update. Edits above the additions marker are the
template's: `status` reports them as `edited`, and `update` leaves such a file alone.

The templates are data of the any-knowledge package (ADR 0017); blueprint finds the folder without importing the package
(the two are independent, an import-linter contract), and judges nothing when it is not installed.
"""

from __future__ import annotations

import difflib
import hashlib
import importlib.util
import re
from pathlib import Path

ADDITIONS = "<!-- shelf-template: repo additions below this line survive a template update -->"
_MARKER = re.compile(r"\A<!-- shelf-template: (?P<name>[a-z-]+) (?P<digest>[0-9a-f]{12}) -->\n")
FOLDER = "docs/agents"


def templates_dir() -> Path | None:
    """The any-knowledge templates folder, or None when the package is not installed."""
    spec = importlib.util.find_spec("any_knowledge")
    if spec is None or not spec.origin:
        return None
    folder = Path(spec.origin).parent / "templates"
    return folder if folder.is_dir() else None


def digest(body: str) -> str:
    """The version of a template text: twelve hex digits of its hash."""
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def stamp(name: str, body: str) -> str:
    """A fresh copy of template `body`: marker, the body, the additions marker, nothing below."""
    return f"<!-- shelf-template: {name} {digest(body)} -->\n{body}{ADDITIONS}\n"


def _split(text: str) -> tuple[re.Match[str] | None, str, str]:
    """(marker, the template part, the repo's additions) of a copy; additions are what follows the additions marker."""
    found = _MARKER.match(text)
    if found is None:
        return None, text, ""
    head, sep, tail = text[found.end() :].partition(f"{ADDITIONS}\n")
    return found, head, tail if sep else ""


def status(text: str, source: Path) -> str:
    """`current`, `behind` (the template moved on), `edited` (the template part was changed by hand) or `unmarked` (no marker)."""
    marker, head, _ = _split(text)
    if marker is None:
        return "unmarked"
    if digest(head) != marker["digest"]:
        return "edited"
    return "current" if marker["digest"] == digest(source.read_text(encoding="utf-8")) else "behind"


def update(text: str, source: Path, name: str) -> str:
    """The copy brought up to the template with its additions kept; an edited copy comes back as it is.

    An unmarked copy is adopted whole: the template, then the old text below the additions marker, so nothing is lost.
    """
    body = source.read_text(encoding="utf-8")
    kind = status(text, source)
    if kind == "edited":
        return text
    if kind == "unmarked":
        return stamp(name, body) + ("" if text == body else text)
    return stamp(name, body) + _split(text)[2]


def diff(text: str, source: Path, label: str) -> str:
    """A unified diff from the repo's template part to the current template (empty when they are the same)."""
    head = _split(text)[1]
    body = source.read_text(encoding="utf-8")
    return "".join(
        difflib.unified_diff(head.splitlines(keepends=True), body.splitlines(keepends=True), f"{label} (yours)", f"{label} (template)")
    )


def copies(repo: Path, folder: Path) -> list[tuple[str, Path, Path]]:
    """`(name, the repo's copy, the template)` for each `docs/agents/<name>.md` of the repo that a template exists for."""
    found = []
    for copy in sorted((repo / FOLDER).glob("*.md")):
        source = folder / "agents" / copy.name
        if source.is_file():
            found.append((copy.stem, copy, source))
    return found
