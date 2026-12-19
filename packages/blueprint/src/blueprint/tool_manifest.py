"""The tool manifest (`tool_manifest.toml`) and the harness permissions computed from it (shelf-nbmm.154).

`allow` = the read rules of the tools the repo's stacks reach. Same manifest and stacks, same output, in manifest order.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import Path
from typing import Final

MANIFEST: Final = Path(__file__).with_name("tool_manifest.toml")


class ToolClass(Enum):
    READ = "read"
    WRITE_LOCAL = "write-local"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"


@dataclass(frozen=True)
class Rule:
    command: str
    tool_class: ToolClass
    args: tuple[str, ...]  # subcommand words after the command; `("",)` is the bare command
    flags: tuple[str, ...]  # non-empty: the rule covers only calls carrying one of them

    def covers(self) -> tuple[str, ...]:
        """The permission patterns this rule names, one per (args, flag) pair."""
        return tuple(_pattern(self.command, words, flag) for words in self.args for flag in self.flags or ("",))


@dataclass(frozen=True)
class Tool:
    command: str
    stacks: tuple[str, ...]  # empty: every repo
    rules: tuple[Rule, ...]


def _pattern(command: str, words: str, flag: str) -> str:
    head = f"{command} {words}".strip()
    return f"Bash({head} *{flag}*)" if flag else f"Bash({head}:*)"


@cache
def _parse_tool_manifest() -> tuple[Tool, ...]:
    data = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    return tuple(
        Tool(
            command=raw["command"],
            stacks=tuple(raw.get("stacks", ())),
            rules=tuple(
                Rule(
                    command=raw["command"],
                    tool_class=ToolClass(rule["class"]),
                    args=tuple(rule.get("args", ("",))),
                    flags=tuple(rule.get("flags", ())),
                )
                for rule in raw.get("rule", ())
            ),
        )
        for raw in data["tool"]
    )


def tools() -> tuple[Tool, ...]:
    return _parse_tool_manifest()


def _reached(tool: Tool, stacks: tuple[str, ...]) -> bool:
    return not tool.stacks or bool(set(tool.stacks) & set(stacks))


def _unique(rules: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(rules))


def allow(stacks: tuple[str, ...]) -> tuple[str, ...]:
    """The read rules of the tools `stacks` reach."""
    return _unique(
        [
            pattern
            for tool in tools()
            if _reached(tool, stacks)
            for rule in tool.rules
            if rule.tool_class is ToolClass.READ and not rule.flags
            for pattern in rule.covers()
        ]
    )


def widened(rule: str) -> bool:
    """True when `rule` (an allow entry) is a call the manifest classes as anything but read: the allowlist drifted wider."""
    for tool in tools():
        for manifest_rule in tool.rules:
            if manifest_rule.tool_class is not ToolClass.READ and rule in manifest_rule.covers():
                return True
    return False
