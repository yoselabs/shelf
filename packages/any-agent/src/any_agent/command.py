"""A command's failure reason, independent of the supervising run's outcome ladder."""

from __future__ import annotations

import re
import shlex
from enum import StrEnum
from pathlib import PurePath
from typing import TYPE_CHECKING, Literal, assert_never

from any_agent._json import record

if TYPE_CHECKING:
    from collections.abc import Sequence


class CommandReason(StrEnum):
    """Diagnostic categories for a finished command; unknown status has no reason."""

    DENIED = "denied"
    CRASHED = "crashed"
    MISSING_TOOL = "missing_tool"
    MISSING_MODULE = "missing_module"
    MISSING_FILE = "missing_file"
    NETWORK = "network"
    FAILED = "failed"
    OK = "ok"
    NO_MATCH = "no_match"
    DIFFERS = "differs"
    FALSE = "false"


@record
class ExitMeaning:
    """A command's typed reason and its success, benign nonzero, or failure category."""

    reason: CommandReason
    module: str | None = None

    @property
    def kind(self) -> Literal["ok", "benign", "failed"]:
        match self.reason:
            case CommandReason.OK:
                return "ok"
            case CommandReason.NO_MATCH | CommandReason.DIFFERS | CommandReason.FALSE:
                return "benign"
            case (
                CommandReason.DENIED
                | CommandReason.CRASHED
                | CommandReason.MISSING_TOOL
                | CommandReason.MISSING_MODULE
                | CommandReason.MISSING_FILE
                | CommandReason.NETWORK
                | CommandReason.FAILED
            ):
                return "failed"
            case _:
                assert_never(self.reason)


_BENIGN = {
    "rg": CommandReason.NO_MATCH,
    "grep": CommandReason.NO_MATCH,
    "egrep": CommandReason.NO_MATCH,
    "fgrep": CommandReason.NO_MATCH,
    "diff": CommandReason.DIFFERS,
    "cmp": CommandReason.DIFFERS,
    "test": CommandReason.FALSE,
    "[": CommandReason.FALSE,
}


def command_word(command: str | Sequence[str]) -> str:
    """Executable basename, or the last simple &&/; command in shell text; ambiguous syntax returns empty.

    Quoted/escaped arguments and comments cannot become commands. Pipelines, background jobs,
    substitutions and multiline shell programs are deliberately unknown. A three-word sh/bash/zsh
    -c/-lc wrapper is unwrapped; argv arguments otherwise remain literal.
    """
    try:
        words = shlex.split(command) if isinstance(command, str) else list(command)
        if len(words) == 3 and PurePath(words[0]).name in ("bash", "sh", "zsh") and words[1] in ("-c", "-lc"):
            command = words[2]
        if not isinstance(command, str):
            return PurePath(words[0]).name if words else ""
        # This is status inference, not a shell parser: unsupported constructs never earn benign status.
        if any(token in command for token in ("$(", "`", "\n", "\r")):
            return ""
        shlex.split(command)
        start, end = 0, len(command)
        parts = r"""'[^']*'|"(?:\\.|[^"\\])*"|\\.|(?<!\S)\#[^\n]*|&&|;|[&|]+"""
        for match in re.finditer(parts, command):
            word = match[0]
            if word in ("&&", ";"):
                if word == ";" and not shlex.split(command[match.end() :], comments=True):
                    end = match.start()
                    break
                start = match.end()
            elif word[0] in "&|":
                return ""
        words = shlex.split(command[start:end], comments=True)
        return PurePath(words[0]).name if words else ""
    except ValueError:
        return ""


def command_exit(
    command: str | Sequence[str], exit_code: int | None, output: str | None = None, *, signal: int | None = None
) -> ExitMeaning | None:
    """Interpret a measured exit with command semantics, using full output before any display truncation.

    Signals and typed diagnostics beat benign rc=1 meanings. Zero stays ok; absent status without
    diagnostics stays unknown. This describes evidence and never authorizes a retry or recovery.
    """
    reason = classify_command(exit_code, output, signal=signal)
    if exit_code == 1 and reason is CommandReason.FAILED:
        reason = _BENIGN.get(command_word(command), reason)
    module = _MODULE.search(output or "") if reason is CommandReason.MISSING_MODULE else None
    return None if reason is None else ExitMeaning(reason=reason, module=module[1] if module else None)


# First match wins, as in the run ladder; command diagnostics never enter that ladder.
_MODULE = re.compile(r"\bNo module named\s+['\"]?([\w.]+)", re.IGNORECASE)
_TEXT_REASONS = (
    (CommandReason.DENIED, r"operation not permitted|permission denied|read-only file system|\b(?:EPERM|EACCES)\b"),
    (CommandReason.CRASHED, r"\bSIG(?:ABRT|SEGV)\b|(?:killed|terminated) by (?:a )?signal\b"),
    (CommandReason.MISSING_MODULE, _MODULE.pattern),
    (
        CommandReason.MISSING_TOOL,
        (
            r"command not found|\bspawn\b[^\n]*\bENOENT\b"
            r"|(?:^|\n)(?:[^\n:]*/)?(?:ba|z|da|k)?sh:\s*(?:line \d+:\s*)?[^\n]*no such file or directory"
            r"|(?:^|\n)(?:[^\n:]*/)?env:\s*[^\n]*no such file or directory"
        ),
    ),
    (CommandReason.MISSING_FILE, r"no such file or directory|\bENOENT\b"),
    (
        CommandReason.NETWORK,
        (
            r"could not resolve host|could not resolve hostname|temporary failure in name resolution"
            r"|connection (?:refused|timed? out|timeout)|connect(?:ion)? timeout|\b(?:ECONNREFUSED|ETIMEDOUT)\b"
            r"|network is unreachable"
        ),
    ),
)
_SIGNAL_TEXT = (
    r"\b(?:SIG(?:ABRT|SEGV|KILL|TERM|INT|HUP|QUIT|BUS|ILL|FPE|PIPE|TRAP|SYS|XCPU|XFSZ)"
    r"|killed|terminated|aborted|segmentation fault|bus error)\b|\bsignal\s+\d+\b"
)


def classify_command(exit_code: int | None, output: str | None = None, *, signal: int | None = None) -> CommandReason | None:
    """Classify measured signal/negative exit first, then zero as ok, then diagnostics (denial, crash, missing module/tool/file, network).

    Shell/env launch diagnostics identify a missing executable; other ENOENT diagnostics identify a path argument. An exit >= 128
    needs signal words to count as a crash. Text is heuristic evidence, never permission to retry. Unknown exit with no diagnostic
    stays None; a known nonzero exit falls back to failed. Pass the full output, before display truncation.
    """
    if signal or (exit_code is not None and exit_code < 0):
        return CommandReason.CRASHED
    if exit_code == 0:
        return CommandReason.OK
    diagnostic = output or ""
    for reason, pattern in _TEXT_REASONS:
        if re.search(pattern, diagnostic, re.IGNORECASE):
            return reason
        if (
            reason is CommandReason.CRASHED
            and exit_code is not None
            and exit_code >= 128
            and re.search(_SIGNAL_TEXT, diagnostic, re.IGNORECASE)
        ):
            return reason
    return None if exit_code is None else CommandReason.FAILED
