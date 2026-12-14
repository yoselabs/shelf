"""Synchronous Claude/Codex PreToolUse transport; normalized calls and wire denials, decisions belong to the caller."""

from __future__ import annotations

import json
import posixpath
import shlex
from typing import Literal

from any_agent._json import Json, obj, opt_str, record
from any_agent.tool_call import file_paths, tool_name


@record
class PolicyHook:
    """A vetted pre-execution command argv and bounded wait. Input/refusal protocols are native to each harness.

    Codex CLI 0.177.3 uses onFailure=block; Claude uses its native exit-2 refusal protocol.
    """

    command: tuple[str, ...]
    timeout: int = 10
    on_failure: Literal["block"] = "block"

    def __post_init__(self) -> None:
        if not self.command or not self.command[0].strip() or any("\0" in arg for arg in self.command):
            msg = "policy hook command must have an executable and contain no NUL"
            raise ValueError(msg)
        if isinstance(self.timeout, bool) or not 1 <= self.timeout <= 600:
            msg = "policy hook timeout must be 1..600 seconds"
            raise ValueError(msg)
        if self.on_failure != "block":
            msg = "policy hooks require on_failure=block"
            raise ValueError(msg)

    def config(self) -> list[str]:
        """Invocation-local TOML: every tool, synchronous command, failure blocking."""
        command = json.dumps(shlex.join(self.command))
        value = 'hooks.PreToolUse=[{hooks=[{type="command",command=' + command
        value += f',timeout={self.timeout},onFailure="block"' + "}]}]"
        return ["-c", "features.hooks=true", "-c", "features.plugins=false", "-c", value]


@record
class HookCall:
    tool: Literal["shell", "patch", "file", "other"]
    command: str
    paths: tuple[str, ...] = ()
    id: str | None = None
    name: str = ""


def hook_input(raw_json: str) -> HookCall:
    """Normalize Claude/Codex PreToolUse input; patch paths are absolute lexical paths, without filesystem reads.

    Unknown tools retain their complete input as JSON. Invalid shapes raise TypeError or ValueError; remote patches raise ValueError.
    """
    raw: Json = json.loads(raw_json)
    if not isinstance(raw, dict) or raw.get("hook_event_name") != "PreToolUse" or not isinstance(raw.get("tool_name"), str):
        msg = "expected a PreToolUse object with tool_name"
        raise ValueError(msg)
    name, value = raw["tool_name"], raw.get("tool_input")
    ident = opt_str(raw.get("tool_use_id"))
    if tool_name(name) in ("read", "edit", "write") and name != "apply_patch":
        if not isinstance(value, dict):
            msg = "file tools require tool_input object"
            raise TypeError(msg)
        return HookCall(tool="file", command="", paths=file_paths(value), id=ident, name=tool_name(name))
    if name not in ("Bash", "apply_patch"):
        return HookCall(tool="other", command=json.dumps(value), paths=file_paths(obj(value)), id=ident, name=name)
    if not isinstance(value, dict) or not isinstance(command := value.get("command"), str):
        msg = "shell and patch inputs require tool_input.command"
        raise TypeError(msg)
    if name == "Bash":
        return HookCall(tool="shell", command=command, id=ident, name="shell")
    cwd = raw.get("cwd")
    if raw.get("tool_target_is_remote") is True or not isinstance(cwd, str) or not cwd.startswith("/"):
        msg = "patch normalization requires a local absolute cwd"
        raise ValueError(msg)
    prefixes = ("*** Add File: ", "*** Update File: ", "*** Delete File: ", "*** Move to: ")
    paths = tuple(
        dict.fromkeys(
            posixpath.normpath(posixpath.join(cwd, line[len(prefix) :]))
            for line in command.splitlines()
            for prefix in prefixes
            if line.startswith(prefix)
        )
    )
    return HookCall(tool="patch", command=command, paths=paths, id=ident, name="edit")


def deny(reason: str) -> str:
    """The verified PreToolUse denial JSON on stdout; exit zero after writing it."""
    return json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    )
