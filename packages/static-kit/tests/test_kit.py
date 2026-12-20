from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from any_proc.testing import runnable_tool

import static_kit

_TESTS = Path(__file__).parent


def test_the_kit_ships_its_modules() -> None:
    assert static_kit.module_names() == [
        "a11y.js",
        "dom.js",
        "elapsed.js",
        "fmt.js",
        "follow.js",
        "hashroute.js",
        "http.js",
        "stream.js",
        "tail.js",
        "words.js",
    ]
    assert all((static_kit.kit_dir() / name).is_file() for name in static_kit.module_names())


def test_a_module_imports_only_a_sibling() -> None:
    for name in static_kit.module_names():
        for line in (static_kit.kit_dir() / name).read_text(encoding="utf-8").splitlines():
            if line.startswith("import "):
                assert 'from "./' in line, f"{name}: {line}"


def test_the_node_suites_pass() -> None:
    node = runnable_tool("node")
    if node is None:
        pytest.skip("node does not start in a plain folder here")
    suites = sorted(str(p) for p in _TESTS.glob("*.test.js"))
    done = subprocess.run([node, "--test", *suites], capture_output=True, text=True, check=False, timeout=120)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-1000:]
