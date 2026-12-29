import signal

import pytest

from any_agent.command import CommandReason, ExitMeaning, classify_command, command_exit, command_word


def known_exit(command: str | list[str], code: int, output: str | None = None, *, signal: int | None = None) -> ExitMeaning:
    found = command_exit(command, code, output, signal=signal)
    assert found is not None
    return found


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
        (1, "ModuleNotFoundError: No module named 'playwright'", None, CommandReason.MISSING_MODULE),
        (1, "/usr/bin/python3: No module named pytest", None, CommandReason.MISSING_MODULE),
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


@pytest.mark.parametrize(
    ("tool", "reason", "template"),
    [
        ("rg", "no_match", "{tool} x"),
        ("grep", "no_match", "{tool} x"),
        ("egrep", "no_match", "{tool} x"),
        ("fgrep", "no_match", "{tool} x"),
        ("diff", "differs", "{tool} x"),
        ("cmp", "differs", "{tool} x"),
        ("test", "false", "{tool} x"),
        ("[", "false", "{tool} x"),
        ("rg", "no_match", "cd 'a b' && {tool} x"),
        ("rg", "no_match", "cat x && {tool} x"),
        ("rg", "no_match", "false; {tool} x"),
        ("rg", "no_match", "cd a && printf x; /usr/bin/{tool} x"),
        ("rg", "no_match", '{tool} "&&"'),
        ("rg", "no_match", '{tool} ";"'),
        ("rg", "no_match", '{tool} --regexp="a && b"'),
        ("rg", "no_match", "{tool} x;"),
        ("rg", "no_match", "{tool};"),
        ("rg", "no_match", "{tool} x; # comment"),
        ("rg", "no_match", "{tool} x # comment && make"),
        ("rg", "no_match", r"{tool} \; x"),
        ("rg", "no_match", r"{tool} \&\& x"),
    ],
)
def test_command_aware_benign_exits(tool, reason, template):
    text = template.format(tool=tool)
    meaning = command_exit(text, 1)
    assert meaning is not None
    assert (meaning.kind, meaning.reason) == ("benign", reason)
    assert command_word(text) == tool
    assert known_exit(text, 2).kind == "failed"


@pytest.mark.parametrize(
    "text",
    [
        "echo rg",
        "printf grep",
        "rg x && make",
        "grep x; false",
        "test x && cd a",
        "rg x | cat",
        "rg x || false",
        "rg 'unterminated",
        "rg x &&",
        "diffuser a b",
        "rg x &",
        "rg x\nmake",
        "rg $(make)",
        "rg `make`",
    ],
)
def test_ambiguous_shell_status_is_not_benign(text):
    assert known_exit(text, 1).kind == "failed"


@pytest.mark.parametrize(
    "output,reason",
    [
        ("Operation not permitted", "denied"),
        ("SIGABRT", "crashed"),
        ("command not found", "missing_tool"),
        ("No such file or directory", "missing_file"),
        ("connection refused", "network"),
    ],
)
def test_diagnostics_beat_benign_status(output, reason):
    meaning = command_exit("rg x", 1, output)
    assert meaning is not None
    assert (meaning.kind, meaning.reason) == ("failed", reason)


def test_argv_is_not_shell_text_and_unknown_stays_unknown():
    assert known_exit(["/fixture/bin/rg", "x; make"], 1).kind == "benign"
    assert known_exit(["echo", "rg"], 1).kind == "failed"
    assert known_exit(["/fixture/bin/bash", "-lc", "cd a && rg x"], 1).kind == "benign"
    assert known_exit("sh -c 'rg x'", 1).kind == "benign"
    assert command_exit("rg x", None) is None
    assert known_exit([], 1).kind == "failed"
    assert known_exit("rg x", 0, "permission denied").kind == "ok"
    assert known_exit("rg x", 1, signal=9).reason is CommandReason.CRASHED


@pytest.mark.parametrize("module", ["PIL", "hermetic", "any_agent"])
@pytest.mark.parametrize("error", ["ModuleNotFoundError", "ImportError"])
def test_missing_python_module_retains_its_name(module, error):
    output = f"Traceback (most recent call last):\n  File '<stdin>', line 1\n{error}: No module named '{module}'"
    meaning = known_exit("python3", 1, output)
    assert (meaning.kind, meaning.reason, meaning.module) == ("failed", "missing_module", module)
    incidental = known_exit("printf", 0, output)
    assert incidental.reason is CommandReason.OK
    assert incidental.module is None
    missing = known_exit("nonexistent-command", 127, "zsh: command not found: nonexistent-command")
    assert missing.reason is CommandReason.MISSING_TOOL
    assert missing.module is None
