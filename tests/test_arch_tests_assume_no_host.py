"""A test names no host layout: no executable at a fixed system path, no PATH made only of system directories.

`/usr/bin/bash`, `/bin/true` and `PATH=/usr/bin:/bin` hold on a Mac and fail on a host that keeps its tools elsewhere (NixOS, a Nix
profile, Homebrew on another prefix); the failure showed only on the second host (2026-12-04: three tests red on Linux, three more
passing by luck). Resolve a tool with `shutil.which`, link the ones a child needs into a folder of the test's own, or run
`sys.executable`. `/bin/sh` and `/usr/bin/env` are the two paths POSIX and every host here guarantee, so they are not seen.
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
_EXE = re.compile(r"^/(?:usr/)?s?bin/\w[\w.-]*$")
_GUARANTEED = {"/bin/sh", "/usr/bin/env"}
_SYSTEM_PATH = re.compile(r"(?:^|:)/(?:usr/)?s?bin(?::|$)")


def _host_paths(source: Source) -> Iterator[Hit]:
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if ":" in node.value and " " not in node.value and "\n" not in node.value and _SYSTEM_PATH.search(node.value):
                yield source.rel, node.lineno
        elif isinstance(node, ast.List | ast.Tuple) and node.elts:
            first = node.elts[0]
            if (
                isinstance(first, ast.Constant)
                and isinstance(first.value, str)
                and _EXE.match(first.value)
                and first.value not in _GUARANTEED
            ):
                yield source.rel, node.lineno


_ALLOWED = {
    **rows(
        "kept: a fake executable path inside a launch spec or an assertion; it is compared, never run",
        ("packages/any-agent/tests/test_access_policy.py", 2),
        ("packages/any-agent/tests/test_claude_events.py", 1),
        ("packages/any-agent/tests/test_codex_events.py", 3),
        ("packages/any-agent/tests/test_opencode_events.py", 1),
        ("packages/any-shell-policy/tests/test_command.py", 1),
        ("packages/any-shell-policy/tests/test_parse.py", 1),
    ),
    **rows(
        "kept: a PATH string that is the input of the function under test (env building, venv stripping); no child runs on it",
        ("packages/child-env/tests/test_child_env.py", 6),
    ),
    **rows(
        "kept: the child is a path-absolute `/usr/bin/env` or `sys.executable` and needs no tool from the PATH it is given",
        ("packages/any-proc/tests/test_run.py", 1),
        ("packages/stream-proc/tests/test_registered.py", 1),
    ),
    **rows(
        "kept: appended to the PATH the test runs under, so no host layout is assumed",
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


def test_a_planted_system_executable_and_a_system_path_are_seen_and_the_guaranteed_ones_are_not(tmp_path: Path) -> None:
    code = (
        'run(["/bin/true"])\nenv = {"PATH": "/usr/bin:/bin"}\nrun(["/bin/sh", "-c", "x"])\nrun(["/usr/bin/env"])\nenv2 = {"PATH": "/bin"}\n'
    )
    assert plant(HOST_PATHS, tmp_path, code, "packages/pkg/tests/test_x.py") == {"packages/pkg/tests/test_x.py": [1, 2]}
