from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import Enum
from functools import cache
from pathlib import Path
from typing import Final, assert_never

MANIFEST: Final = Path(__file__).with_name("tool_manifest.toml")


class ToolClass(Enum):
    READ = "read"
    GATE = "gate"
    WRITE_LOCAL = "write-local"
    NETWORK = "network"
    DESTRUCTIVE = "destructive"


@dataclass(frozen=True)
class Rule:
    command: str
    tool_class: ToolClass
    args: tuple[str, ...]
    flags: tuple[str, ...]

    def covers(self) -> tuple[str, ...]:
        if self.tool_class is ToolClass.GATE:
            return tuple(f"Bash({self.command} {words})" for words in self.args)
        return tuple(_pattern(self.command, words, flag) for words in self.args for flag in self.flags or ("",))


@dataclass(frozen=True)
class Tool:
    command: str
    stacks: tuple[str, ...]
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
    for tool in tools():
        for manifest_rule in tool.rules:
            match manifest_rule.tool_class:
                case ToolClass.READ | ToolClass.GATE:
                    continue
                case ToolClass.WRITE_LOCAL | ToolClass.NETWORK | ToolClass.DESTRUCTIVE:
                    if rule in manifest_rule.covers():
                        return True
                case _:
                    assert_never(manifest_rule.tool_class)
    return False


def gate_allow(stacks: tuple[str, ...]) -> tuple[str, ...]:
    return _unique(
        [
            pattern
            for tool in tools()
            if _reached(tool, stacks)
            for rule in tool.rules
            if rule.tool_class is ToolClass.GATE
            for pattern in rule.covers()
        ]
    )
