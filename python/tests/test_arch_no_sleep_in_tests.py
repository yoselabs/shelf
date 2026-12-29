from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

from any_arch import Rule, plant, rows

from tests.arch_keys import DEBT_UNTIL

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_MODULES = {"time", "asyncio", "anyio"}
_SCOPE = ("{member}/tests/**/*.py", "tests/**/*.py")


def _from_sleep(tree: ast.AST) -> set[str]:
    return {
        a.asname or a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module in _MODULES
        for a in n.names
        if a.name == "sleep"
    }


def _sleeps(source: Source) -> Iterator[Hit]:
    bare = _from_sleep(source.tree)
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        dotted = isinstance(fn, ast.Attribute) and fn.attr == "sleep" and isinstance(fn.value, ast.Name) and fn.value.id in _MODULES
        if not (dotted or (isinstance(fn, ast.Name) and fn.id in bare)):
            continue
        if node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == 0:
            continue
        yield source.rel, node.lineno


_ALLOWED = {
    **rows(
        "kept: a state poll with a deadline for a grandchild to start or a process group to vanish; there is no event to wait on",
        ("any-proc/tests/test_children.py", 1),
        ("any-dev/tests/conftest.py", 1),
    ),
    **rows(
        "kept: holds a child process or a task open for a long time until the test kills or cancels it",
        ("any-json-doc/tests/test_doc.py", 1),
        ("any-pipeline/tests/test_pipeline_runs.py", 4),
        ("any-stt/tests/test_speech_adapters.py", 2),
        ("any-supervise/tests/_worker.py", 1),
        ("any-llm/tests/test_codex_process.py", 1),
        ("async-scope/tests/test_asgi.py", 2),
        ("async-scope/tests/test_cleanup.py", 5),
        ("stream-proc/tests/test_capture.py", 1),
        ("stream-proc/tests/test_detach.py", 1),
        ("stream-proc/tests/test_procmac.py", 1),
        ("stream-proc/tests/test_pump.py", 1),
        ("stream-proc/tests/test_stop_report.py", 2),
    ),
    **rows(
        "debt: waits by the clock; wait on an Event, a state poll with a deadline, or a fake clock instead",
        ("any-browser/tests/test_playwright_backend.py", 7),
        ("any-browser/tests/test_zendriver_backend.py", 1),
        ("any-lease/tests/test_lease_processes.py", 2),
        ("any-lease/tests/test_leases.py", 3),
        ("any-lease/tests/test_run_cli.py", 1),
        ("any-stt/tests/test_drain.py", 2),
        ("any-supervise/tests/test_fleet.py", 1),
        ("async-scope/tests/test_async_scope.py", 1),
        ("async-scope/tests/test_property_async_scope.py", 1),
        ("async-scope/tests/test_spawn.py", 2),
        ("async-scope/tests/test_to_thread_joined.py", 3),
        ("git-porcelain/tests/test_real_read_timeout.py", 2),
        ("jsonl-log/tests/test_rotate_lock.py", 1),
        ("mcp-bridge/tests/test_mcp_bridge.py", 2),
        ("process-lock/tests/test_lock_features.py", 1),
    ),
}

SLEEPS = Rule(
    "sleep-in-tests",
    "wait for the event or condition, not the clock; a converted file: shrink its row",
    _sleeps,
    _ALLOWED,
    kinds=("kept", "debt"),
    scope=_SCOPE,
    debt_until=DEBT_UNTIL,
)


def test_a_planted_sleep_is_seen_and_a_yield_is_not(tmp_path: Path) -> None:
    code = (
        "import time\nimport asyncio\nfrom time import sleep as nap\ntime.sleep(1)\nnap(2)\n"
        "async def f():\n    await asyncio.sleep(0)\n    await asyncio.sleep(0.1)\n"
    )
    assert plant(SLEEPS, tmp_path, code, "packages/pkg/tests/test_x.py") == {"packages/pkg/tests/test_x.py": [4, 5, 8]}
