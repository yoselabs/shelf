from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from any_arch import Rule, plant, rows

from tests.arch_keys import DEBT_UNTIL

if TYPE_CHECKING:
    from collections.abc import Iterator

    from any_arch import Hit, Source

_ROOT = Path(__file__).resolve().parent.parent
_OWNER = "stream-proc"
_SPAWNERS = ("stream-proc", "any-proc", "git-porcelain")
_SPAWN_CALLS = {"run", "Popen", "call", "check_call", "check_output"}
_SCOPE = ("{member}/src/**/*.py", "tools/**/*.py")

_KILL_ALLOWED = {
    **rows(
        "kept: standalone consumer hook cannot import stream-proc; detached worker kills each transport group on its bounded timeout",
        "blueprint/src/blueprint/task_sync.py",
    ),
    **rows(
        "debt: the child leads a group of its own and a watcher SIGKILLs the group by pgid after the owner is SIGKILLed; "
        "stream_proc.run owns the pipes and wants callbacks, it hands back no raw Popen for a test to hold",
        "any-proc/src/any_proc/testing.py",
    ),
    **rows(
        "kept: call() owns text pipes, stdin arguments and an rlimit preexec that stream_proc.run does not take; "
        "the session is what lets stream_proc.stop_tree stop the whole tree on a timeout",
        "any-proc/src/any_proc/run.py",
    ),
    **rows("debt: session spawn only: wait4 alone gives ru_maxrss", "any-stt/src/any_stt/adapters/_child.py"),
    **rows(
        "debt: SIGKILL of a worker group by pgid, no Popen in hand (stop_tree needs one)",
        "any-llm/src/any_llm/providers/_agent.py",
    ),
    **rows(
        "kept: the temp-root deleter must outlive the gate; blueprint does not depend on stream-proc, and spawn_detached "
        "raises when the child has already exited",
        "blueprint/src/blueprint/scratch_root.py",
    ),
}

_UNBOUNDED_ALLOWED = {
    **rows(
        "kept: standalone hook Popen detaches a three-attempt worker; each transport uses communicate(timeout) and kills its group",
        "blueprint/src/blueprint/task_sync.py",
    ),
    **rows(
        "kept: Popen runs up to four audits at once, each read through communicate(timeout=RUN_TIMEOUT) and killed on expiry; "
        "Popen itself has no timeout argument",
        "tools/corpus_diff/corpus_diff.py",
    ),
    **rows(
        "kept: the run wrapper waits on an arbitrary user command, a deadline would kill it",
        "any-lease/src/any_lease/__main__.py",
    ),
    **rows("kept: runs the repo's whole test suite, which has no fixed duration", "blueprint/src/blueprint/gate_test.py"),
}


def _is(node: ast.expr, module: str, names: set[str]) -> bool:
    return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == module and node.attr in names


def _from_imports(tree: ast.AST, module: str) -> set[str]:
    return {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == module for a in n.names}


def _kills(source: Source) -> Iterator[Hit]:
    if source.package == _OWNER:
        return
    bare_killpg = _from_imports(source.tree, "os") & {"killpg"}
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if _is(fn, "os", {"killpg"}) or (isinstance(fn, ast.Name) and fn.id in bare_killpg):
            yield source.rel, node.lineno
        if _is(fn, "os", {"kill"}) and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and node.args[1].value == 0:
            yield source.rel, node.lineno
        for kw in node.keywords:
            if kw.arg == "start_new_session" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                yield source.rel, node.lineno


def _unbounded(source: Source) -> Iterator[Hit]:
    if source.package in _SPAWNERS:
        return
    bare = _from_imports(source.tree, "subprocess") & _SPAWN_CALLS
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        spawns = _is(fn, "subprocess", _SPAWN_CALLS) or (isinstance(fn, ast.Name) and fn.id in bare)
        if spawns and not any(kw.arg == "timeout" for kw in node.keywords):
            yield source.rel, node.lineno


KILLS = Rule(
    "kill-and-session",
    "signal and session spawn belong to stream-proc (stop_tree, run, alive); a moved file: delete its row",
    _kills,
    _KILL_ALLOWED,
    scope=_SCOPE,
    debt_until=DEBT_UNTIL,
)
UNBOUNDED = Rule(
    "unbounded-subprocess",
    "give it timeout= or run it through stream_proc.capture/any_proc.call; a bounded file: delete its row",
    _unbounded,
    _UNBOUNDED_ALLOWED,
    scope=_SCOPE,
    debt_until=DEBT_UNTIL,
)


@pytest.mark.parametrize(
    ("source", "kill", "unbounded"),
    [
        ("import os\nos.killpg(1, 9)", 1, 0),
        ("from os import killpg\nkillpg(1, 9)", 1, 0),
        ("import os\nos.kill(5, 0)", 1, 0),
        ("import os\nos.kill(5, 9)", 0, 0),
        ("import subprocess\nsubprocess.Popen(['x'], start_new_session=True)", 1, 1),
        ("import subprocess\nsubprocess.Popen(['x'], start_new_session=flag)", 0, 1),
        ("import subprocess\nsubprocess.run(['x'], timeout=5)", 0, 0),
        ("import subprocess\nsubprocess.run(['x'])", 0, 1),
        ("from subprocess import run\nrun(['x'])", 0, 1),
    ],
)
def test_the_scanner_sees_what_it_claims_to(tmp_path: Path, source: str, kill: int, unbounded: int) -> None:
    def count(rule: Rule, name: str) -> int:
        return sum(len(lines) for lines in plant(rule, tmp_path / name, source).values())

    assert (count(KILLS, "kill"), count(UNBOUNDED, "unbounded")) == (kill, unbounded)


def test_the_owners_are_not_scanned(tmp_path: Path) -> None:
    source = "import os, subprocess\nos.killpg(1, 9)\nsubprocess.run(['x'])\n"
    assert plant(KILLS, tmp_path / "a", source, "packages/stream-proc/src/stream_proc/mod.py") == {}
    assert plant(UNBOUNDED, tmp_path / "b", source, "packages/any-proc/src/any_proc/mod.py") == {}
