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
        (-9, None, None, CommandReason.CRASHED),
        pytest.param(None, None, signal.SIGTERM, CommandReason.CRASHED, id="None-None-15-crashed"),
        (134, "Chrome Helper terminated with SIGABRT", None, CommandReason.CRASHED),
        (1, "Chrome ... SIGABRT", None, CommandReason.CRASHED),
        (139, "Segmentation fault (core dumped)", None, CommandReason.CRASHED),
        (137, "zsh: killed     node build.js", None, CommandReason.CRASHED),
        (143, "terminated by signal 15", None, CommandReason.CRASHED),
        (130, "ordinary failure with no signal evidence", None, CommandReason.FAILED),
        (127, "zsh: command not found: playwright", None, CommandReason.MISSING_TOOL),
        (1, "ModuleNotFoundError: No module named 'playwright'", None, CommandReason.MISSING_MODULE),
        (1, "cat: /opt/homebrew/bin/playwright: No such file or directory", None, CommandReason.MISSING_FILE),
        (6, "curl: (6) Could not resolve host: example.invalid", None, CommandReason.NETWORK),
        (2, "TS2305: Module './api' has no exported member 'run'.", None, CommandReason.FAILED),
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
        pytest.param("rg", "no_match", "{tool} x", id="rest-017-0"),
        pytest.param("grep", "no_match", "{tool} x", id="rest-017-1"),
        pytest.param("diff", "differs", "{tool} x", id="rest-017-4"),
        pytest.param("test", "false", "{tool} x", id="rest-017-6"),
        pytest.param("egrep", "no_match", "{tool} x", id="egrep"),
        pytest.param("fgrep", "no_match", "{tool} x", id="fgrep"),
        pytest.param("cmp", "differs", "{tool} x", id="cmp"),
        pytest.param("[", "false", "{tool} x", id="bracket"),
        pytest.param("rg", "no_match", "cd 'a b' && {tool} x", id="rest-017-8"),
        pytest.param("rg", "no_match", "cd a && printf x; /usr/bin/{tool} x", id="rest-017-11"),
        pytest.param("rg", "no_match", '{tool} "&&"', id="rest-017-12"),
        pytest.param("rg", "no_match", "{tool} x;", id="rest-017-15"),
        pytest.param("rg", "no_match", "{tool} x; # comment", id="rest-017-17"),
        pytest.param("rg", "no_match", "{tool} \\; x", id="rest-017-19"),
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
        pytest.param("echo rg", id="rest-033-0"),
        pytest.param("rg x && make", id="rest-033-2"),
        pytest.param("grep x; false", id="rest-033-3"),
        pytest.param("test x && cd a", id="rest-033-4"),
        pytest.param("rg x | cat", id="rest-033-5"),
        pytest.param("rg x || false", id="rest-033-6"),
        pytest.param("rg 'unterminated", id="rest-033-7"),
        pytest.param("rg x &&", id="rest-033-8"),
        pytest.param("rg x &", id="rest-033-10"),
        pytest.param("rg x\nmake", id="rest-033-11"),
        pytest.param("rg $(make)", id="rest-033-12"),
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


@pytest.mark.parametrize(
    ("error", "module"),
    [
        pytest.param("ModuleNotFoundError", "PIL", id="rest-170-0"),
    ],
)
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
