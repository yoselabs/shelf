"""A test names no host layout: no executable at a fixed system path, no PATH made only of system directories.

`/usr/bin/bash`, `/bin/true` and `PATH=/usr/bin:/bin` hold on a Mac and fail on a host that keeps its tools elsewhere (NixOS, a Nix
profile, Homebrew on another prefix); the failure showed only on the second host (2026-12-04: three tests red on Linux, three more
passing by luck). Resolve a tool with `shutil.which`, link the ones a child needs into a folder of the test's own, or run
`sys.executable`. `/bin/sh` and `/usr/bin/env` are the two paths POSIX and every host here guarantee, so they are not seen.
Every string is matched: an executable anywhere in an argv or a call, a `#!` line naming a shell other than sh, a `PATH` value naming a
system directory, and a PATH joined from system directories only, a command line whose program is one.
Each row is a file that still names one, with the reason it is safe: a path that is only a name in an assertion or fake, never run.
A new one never joins; a file that names fewer shrinks its row; a file that names none loses it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING

from any_arch import Rule, check, plant, rows

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_EXE = re.compile(r"^/(?:usr/)?(?:local/)?s?bin/\w[\w.-]*$")
_SHEBANG = re.compile(r"^#!\s*/(?:usr/)?(?:local/)?s?bin/(?!sh\b|env\b)\w")
_GUARANTEED = {"/bin/sh", "/usr/bin/env"}
_SYSTEM_DIR = re.compile(r"^/(?:usr/)?(?:local/)?s?bin$")
_SYSTEM_PATH = re.compile(r"(?:^|:)/(?:usr/)?(?:local/)?s?bin(?::|$)")


def _strings(node: ast.AST) -> Iterator[ast.Constant]:
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n


def _is_path_pair(key: ast.AST | None, value: ast.AST) -> bool:
    """`"PATH": <value>` (a dict, a subscript store, a setenv call) whose value names a system directory."""
    return isinstance(key, ast.Constant) and key.value == "PATH" and any(_SYSTEM_PATH.search(c.value) for c in _strings(value))


def _host_paths(source: Source) -> Iterator[Hit]:
    seen: set[int] = set()
    docstrings = {id(n.value) for n in ast.walk(source.tree) if isinstance(n, ast.Expr)}  # a bare string statement is prose, never run
    for walked in ast.walk(source.tree):
        node, found = walked, False
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            text = node.value
            found = bool(
                (_EXE.match(text) and text not in _GUARANTEED)
                or (len(words := text.split()) > 1 and "\n" not in text and _EXE.match(words[0]) and words[0] not in _GUARANTEED)
                or _SHEBANG.match(text)
                or (":" in text and " " not in text and "\n" not in text and _SYSTEM_PATH.search(text))
            )
        elif isinstance(node, ast.Dict):
            bad = [v for k, v in zip(node.keys, node.values, strict=True) if _is_path_pair(k, v)]
            found, node = bool(bad), (bad[0] if bad else node)  # the line of the value, where the constant is
        elif isinstance(node, ast.Assign):
            found = any(isinstance(t, ast.Subscript) and _is_path_pair(t.slice, node.value) for t in node.targets)
        elif isinstance(node, ast.Call):
            joined = isinstance(node.func, ast.Attribute) and node.func.attr == "join" and node.args
            parts = node.args[0] if joined else None
            found = (  # os.pathsep.join(["/usr/bin", "/bin"]): a PATH built only of system directories
                isinstance(parts, ast.List | ast.Tuple)
                and bool(parts.elts)
                and all(isinstance(e, ast.Constant) and isinstance(e.value, str) and _SYSTEM_DIR.match(e.value) for e in parts.elts)
            ) or (len(node.args) >= 2 and _is_path_pair(node.args[0], node.args[1]))
        if found and (line := node.lineno) not in seen:  # one hit per line, whichever probe saw it
            seen.add(line)
            yield source.rel, line


_ALLOWED = {
    **rows(
        "kept: a fake executable path inside a launch spec or an assertion; it is compared, never run",
        ("packages/any-agent/tests/test_access_policy.py", 4),
        ("packages/any-agent/tests/test_claude_events.py", 2),
        ("packages/any-agent/tests/test_codex_events.py", 4),
        ("packages/any-agent/tests/test_model_and_version.py", 1),
        ("packages/any-agent/tests/test_opencode_events.py", 2),
        ("packages/any-shell-policy/tests/test_command.py", 2),
        ("packages/any-shell-policy/tests/test_parse.py", 1),
    ),
    **rows(
        "kept: a PATH string that is the input of the function under test (env building, venv stripping, launch rules); no child runs",
        ("packages/any-agent/tests/test_claude_launch_rules.py", 10),
        ("packages/any-agent/tests/test_sealed_launch.py", 5),
        ("packages/any-llm/tests/test_adapters.py", 2),
        ("packages/child-env/tests/test_build_env.py", 13),
        ("packages/child-env/tests/test_child_env.py", 8),
        ("packages/gate-runner/tests/test_notice.py", 2),
    ),
    **rows(
        "kept: the child is a path-absolute `/usr/bin/env` or `sys.executable` and needs no tool from the PATH it is given",
        ("packages/any-proc/tests/test_run.py", 1),
        ("packages/stream-proc/tests/test_registered.py", 1),
    ),
    **rows(
        "kept: system directories put in front of the PATH the test runs under (the rest follows), so the host's tools still resolve",
        ("packages/shelf-vendor/tests/test_vendor.py", 1),
    ),
    **rows(
        "kept: launchd is macOS only; its plist paths are the Mac's by definition",
        ("packages/launchd-agent/tests/test_launchd_agent.py", 8),
        ("packages/launchd-agent/tests/test_launchd_agent_testing_features.py", 1),
    ),
}

HOST_PATHS = Rule(
    "tests-assume-no-host",
    "resolve the tool with shutil.which, link it into a folder of the test's own, or run sys.executable",
    _host_paths,
    _ALLOWED,
    kinds=("kept",),
    scope=("packages/*/tests/**/*.py", "tests/**/*.py"),
)


def test_tests_name_no_host_layout_beyond_the_rows_that_list_them() -> None:
    check(HOST_PATHS, _ROOT)


_PLANTED = {
    1: 'run(["/bin/true"])',
    2: 'run("/bin/true")',
    3: 'SHELLS = ("/bin/sh", "/bin/bash")',
    4: 'env = {"PATH": "/usr/bin:/bin"}',
    5: 'env = {"PATH": "/bin"}',
    6: 'p = os.pathsep.join(["/usr/bin", "/bin"])',
    7: 'script = "#!/bin/bash\\necho hi\\n"',
    8: 'monkeypatch.setenv("PATH", "/usr/bin:/bin")',
    9: 'env["PATH"] = "/usr/bin"',
    10: 'p = f"{tools}:/usr/bin:/bin"',
    11: 'run("/usr/bin/git status", shell=True)',
    12: 'cmd = "/bin/true -v"',
}
_CLEAN = [
    'run("/bin/sh -c x", shell=True)',
    'run("/usr/bin/env git status", shell=True)',
    'msg = "see /usr/bin/git for details"',
    'run(["/bin/sh", "-c", "x"])',
    'run(["/usr/bin/env"])',
    'script = "#!/bin/sh\\n"',
    'script = "#!/usr/bin/env bash\\n"',
    'x = {"PATH": str(d)}',
]


def test_each_planted_probe_is_seen_and_the_guaranteed_paths_are_not(tmp_path: Path) -> None:
    code = "\n".join([*_PLANTED.values(), *_CLEAN]) + "\n"
    assert plant(HOST_PATHS, tmp_path, code, "packages/pkg/tests/test_x.py") == {"packages/pkg/tests/test_x.py": list(_PLANTED)}
