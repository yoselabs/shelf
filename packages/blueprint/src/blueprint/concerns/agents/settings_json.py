"""Editing `.claude/settings.json` text: the shared helpers of the rows that fix it (no row is registered here)."""

from __future__ import annotations

import json

SETTINGS = ".claude/settings.json"


def json_indent(text: str) -> int:
    """The indent the JSON `text` already uses (2 when it shows none)."""
    for line in text.splitlines()[1:]:
        if line.startswith(" "):
            return len(line) - len(line.lstrip(" "))
    return 2


def merge(text: str, rules: list[str]) -> str:
    """`text` with `rules` appended to `permissions.allow`; every other key and rule stays."""
    data = json.loads(text)
    have = data.setdefault("permissions", {}).setdefault("allow", [])
    have.extend(rule for rule in rules if rule not in have)
    return json.dumps(data, indent=json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
