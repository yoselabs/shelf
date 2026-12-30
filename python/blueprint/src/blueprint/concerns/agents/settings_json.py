from __future__ import annotations

import json

from blueprint import json_layout

SETTINGS = ".claude/settings.json"


def merge(text: str, rules: list[str]) -> str:
    data = json.loads(text)
    have = data.setdefault("permissions", {}).setdefault("allow", [])
    have.extend(rule for rule in rules if rule not in have)
    return json.dumps(data, indent=json_layout.json_indent(text), ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
