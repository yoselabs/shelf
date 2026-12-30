from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from blueprint.recipes.check_dockerfile_pins import ARG, FROM, logical_lines, substitute

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class Stage:
    name: str
    line: int
    user: str = ""
    user_line: int = 0
    healthcheck: bool = False


def stages(path: Path) -> list[Stage]:
    found: list[Stage] = []
    aliases: dict[str, Stage] = {}
    args: dict[str, str] = {}
    for line, text in logical_lines(path.read_text(encoding="utf-8")):
        if match := ARG.match(text):
            if match[2] is not None:
                args[match[1]] = match[2].strip("\"'")
        elif match := FROM.match(text):
            base, _ = substitute(match[1], args)
            name = match[2] or str(len(found))
            parent = aliases.get(base.lower())
            stage = replace(parent, name=name, line=line) if parent else Stage(name, line)
            found.append(stage)
            aliases[name.lower()] = stage
            aliases[str(len(found) - 1)] = stage
        elif found:
            op, value = [*text.split(maxsplit=1), ""][:2]
            if op.upper() == "USER":
                found[-1].user = substitute(value.strip(), args)[0]
                found[-1].user_line = line
            elif op.upper() == "HEALTHCHECK":
                found[-1].healthcheck = value.strip().upper() != "NONE"
    return found
