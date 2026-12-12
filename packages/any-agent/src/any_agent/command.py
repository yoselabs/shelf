"""A command's failure reason, independent of the supervising run's outcome ladder."""

from __future__ import annotations

import re
from enum import StrEnum


class CommandReason(StrEnum):
    """Diagnostic categories for a finished command; unknown status has no reason."""

    DENIED = "denied"
    CRASHED = "crashed"
    MISSING_TOOL = "missing_tool"
    MISSING_FILE = "missing_file"
    NETWORK = "network"
    FAILED = "failed"
    OK = "ok"


# First match wins, as in the run ladder; command diagnostics never enter that ladder.
_TEXT_REASONS = (
    (CommandReason.DENIED, r"operation not permitted|permission denied|read-only file system|\b(?:EPERM|EACCES)\b"),
    (CommandReason.CRASHED, r"\bSIG(?:ABRT|SEGV)\b|(?:killed|terminated) by (?:a )?signal\b"),
    (
        CommandReason.MISSING_TOOL,
        (
            r"command not found|\bModuleNotFoundError\b|\bNo module named\b|\bspawn\b[^\n]*\bENOENT\b"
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
    """Classify measured signal/negative exit first, then zero as ok, then diagnostics (denial, crash, missing tool/file, network).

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
