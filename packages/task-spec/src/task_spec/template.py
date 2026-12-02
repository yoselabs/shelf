"""Task body templates. Fill every ``<...>`` and the body passes ``task-spec lint one``."""

from __future__ import annotations

KINDS = ("feature", "bug")

_COMMON = """## Touches
- `<repo-relative path> (new)`

## Acceptance Criteria
- `<command>` <expected result>

## Decisions
D1: <decision>. Owner: "<verbatim quote>" (<name>, <YYYY-MM-DD>, <source>)
"""

_WHY = {
    "feature": "## Why\n<the need this serves and who it serves>\n\n",
    "bug": "## Why\n<what breaks, the input that breaks it, and the observed versus expected result>\n\n",
}


def template(kind: str) -> str:
    return _WHY[kind] + _COMMON
