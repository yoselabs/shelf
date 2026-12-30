from __future__ import annotations

import re

from blueprint.parts_folder import FOLDER

SETTING = "set allow-duplicate-recipes"
_HEADER = (
    "# The gate runner is just (ADR 0023), pinned as the `rust-just` dev dependency: `uv run just check`.\n"
    'set shell := ["bash", "-euo", "pipefail", "-c"]\n'
)


def statement(name: str) -> str:
    return f"import '{name}'"


def root_parts(rendered: dict[str, str]) -> list[str]:
    return [name for name in rendered if name.endswith(".just") and "/" not in name.removeprefix(f"{FOLDER}/")]


def with_parts(existing: str, rendered: dict[str, str]) -> str:
    existing = without_obsolete(existing, rendered)
    lines = [] if existing else [_HEADER]
    if SETTING not in existing:
        lines.append(SETTING)
    lines += [statement(name) for name in root_parts(rendered) if statement(name) not in existing]
    if not lines:
        return existing
    return "\n".join(lines).rstrip("\n") + "\n" + ("\n" + existing if existing else "")


def without_obsolete(text: str, rendered: dict[str, str]) -> str:
    pattern = rf"(?m)^import\??\s+['\"]({re.escape(FOLDER)}/[^/'\"\n]+\.just)['\"][ \t]*\n?"
    return re.sub(pattern, lambda match: match[0] if match[1] in rendered else "", text)
