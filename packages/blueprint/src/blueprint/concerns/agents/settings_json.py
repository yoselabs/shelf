from __future__ import annotations

import json

SETTINGS = ".claude/settings.json"


def json_indent(text: str) -> int:
    for line in text.splitlines()[1:]:
        if line.startswith(" "):
            return len(line) - len(line.lstrip(" "))
    return 2


def merge(text: str, rules: list[str]) -> str:
    data = json.loads(text)
    have = data.setdefault("permissions", {}).setdefault("allow", [])
    have.extend(rule for rule in rules if rule not in have)
    return json.dumps(data, indent=json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
