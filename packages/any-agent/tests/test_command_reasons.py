"""A finished command's measured status and diagnostic text explain its failure without a model."""

import signal

import pytest

from any_agent.command import CommandReason, classify_command


@pytest.mark.parametrize(
    ("code", "output", "sig", "reason"),
    [
        (1, "zsh: operation not permitted", None, CommandReason.DENIED),
        (126, "bash: ./build: Permission denied", None, CommandReason.DENIED),
        (1, "mkdir: /out: Read-only file system", None, CommandReason.DENIED),
        (1, "Error: EPERM: operation not permitted, open '/work/out'", None, CommandReason.DENIED),
        (1, "OSError: [Errno 13] EACCES", None, CommandReason.DENIED),
        (-9, None, None, CommandReason.CRASHED),
        (None, None, signal.SIGTERM, CommandReason.CRASHED),
        (134, "Chrome Helper terminated with SIGABRT", None, CommandReason.CRASHED),
        (1, "Chrome ... SIGABRT", None, CommandReason.CRASHED),
        (139, "Segmentation fault (core dumped)", None, CommandReason.CRASHED),
        (137, "zsh: killed     node build.js", None, CommandReason.CRASHED),
        (143, "terminated by signal 15", None, CommandReason.CRASHED),
        (130, "ordinary failure with no signal evidence", None, CommandReason.FAILED),
        (127, "zsh: command not found: playwright", None, CommandReason.MISSING_TOOL),
        (127, "bash: line 1: playwright: command not found", None, CommandReason.MISSING_TOOL),
        (127, "zsh: no such file or directory: /opt/homebrew/bin/playwright", None, CommandReason.MISSING_TOOL),
        (127, "bash: line 1: /opt/homebrew/bin/playwright: No such file or directory", None, CommandReason.MISSING_TOOL),
        (127, "env: 'playwright': No such file or directory", None, CommandReason.MISSING_TOOL),
        (1, "ModuleNotFoundError: No module named 'playwright'", None, CommandReason.MISSING_TOOL),
        (1, "/usr/bin/python3: No module named pytest", None, CommandReason.MISSING_TOOL),
        (1, "Error: spawn playwright ENOENT", None, CommandReason.MISSING_TOOL),
        (1, "cat: /opt/homebrew/bin/playwright: No such file or directory", None, CommandReason.MISSING_FILE),
        (2, "ls: cannot access './results': No such file or directory", None, CommandReason.MISSING_FILE),
        (1, "FileNotFoundError: [Errno 2] No such file or directory: '/tmp/report'", None, CommandReason.MISSING_FILE),
        (1, "Error: ENOENT: no such file or directory, open '/tmp/report'", None, CommandReason.MISSING_FILE),
        (6, "curl: (6) Could not resolve host: example.invalid", None, CommandReason.NETWORK),
        (1, "connect ECONNREFUSED 127.0.0.1:8080", None, CommandReason.NETWORK),
        (7, "curl: (7) Failed to connect: Connection refused", None, CommandReason.NETWORK),
        (28, "curl: (28) Connection timed out after 1000 milliseconds", None, CommandReason.NETWORK),
        (1, "requests.exceptions.ConnectTimeout: connection timeout", None, CommandReason.NETWORK),
        (2, "TS2305: Module './api' has no exported member 'run'.", None, CommandReason.FAILED),
        (1, "test exceeded its timeout", None, CommandReason.FAILED),
        (1, "accesstest failed; signal handler installed", None, CommandReason.FAILED),
        (0, "tests include Permission denied and SIGSEGV", None, CommandReason.OK),
        (0, None, None, CommandReason.OK),
        (1, None, None, CommandReason.FAILED),
        (None, None, None, None),
        (None, "command completed", None, None),
        (None, "zsh: operation not permitted", None, CommandReason.DENIED),
        (1, "Operation not permitted; connection refused", None, CommandReason.DENIED),
        (-6, "Operation not permitted", None, CommandReason.CRASHED),
    ],
)
def test_finished_command_reason(code, output, sig, reason):
    assert classify_command(code, output, signal=sig) is reason
