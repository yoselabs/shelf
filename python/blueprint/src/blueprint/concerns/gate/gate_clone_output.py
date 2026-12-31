from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import subprocess

_FAILED_STEP = re.compile(r"^FAIL (?P<name>.+?) \(exit -?\d+\) \S+s \|(?: log (?P<log>.+?)(?: \| rerun: .+)?$)?", re.MULTILINE)
_TEST_ID = re.compile(r"^(?:FAILED|not ok) .+$", re.MULTILINE)
_RUNNER_LINE = re.compile(r"^(?:error: [Rr]ecipe `|gate ok: )")
_FAILED_RECIPE = re.compile(r"^error: [Rr]ecipe `([^`]+)` failed", re.MULTILINE)
TAIL_LINES = 20
NAMED_TESTS = 3
_LINE_CUT = 200


def cause_of(done: subprocess.CompletedProcess[str]) -> str:
    for stream in (done.stderr, done.stdout):
        lines = [line.strip() for line in stream.splitlines() if line.strip() and not _RUNNER_LINE.match(line.strip())]
        if lines:
            return lines[-1]
    return "no output"


def clone_log_root(repo: Path) -> Path | None:
    git_dir = repo / ".git"
    if git_dir.is_file():
        git_dir = (repo / git_dir.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()).resolve()
    if not git_dir.is_dir():
        return None
    shared = git_dir / "commondir"
    if shared.is_file():
        git_dir = (git_dir / shared.read_text(encoding="utf-8").strip()).resolve()
    root = git_dir / "gate-logs" / "blueprint-verify"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _tail(text: str) -> list[str]:
    lines = [line[:_LINE_CUT] for line in text.splitlines() if line.strip() and not _RUNNER_LINE.match(line.strip())]
    return lines[-TAIL_LINES:]


def _summary(tests: list[str], tail: list[str], fallback: str) -> str:
    if not tests:
        return tail[-1] if tail else fallback
    more = f" (and {len(tests) - NAMED_TESTS} more)" if len(tests) > NAMED_TESTS else ""
    return "; ".join(line[:_LINE_CUT] for line in tests[:NAMED_TESTS]) + more


def _step_log(log: str | None, output: str) -> str:
    path = Path(log.strip()) if log else None
    if path is None or not path.is_file():
        return output
    return path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: display


def red_gate_evidence(done: subprocess.CompletedProcess[str], took: int, root: Path | None) -> str:
    output = f"{done.stdout}\n{done.stderr}"
    steps = [(found["name"], found["log"]) for found in _FAILED_STEP.finditer(output)]
    if not steps:
        kept = root / "clone-check.log" if root is not None else None
        if kept is not None:
            kept.write_text(output, encoding="utf-8")
        where = f" (log: {kept})" if kept is not None else ""
        recipes = [name for name in _FAILED_RECIPE.findall(output) if name != "check"]
        recipe = f"recipe {recipes[-1]} " if recipes else ""
        summary = _summary([line.strip() for line in _TEST_ID.findall(output)], [], cause_of(done))
        tail = "\n".join(_tail(done.stdout) + _tail(done.stderr))
        return f"`just check` {recipe}fails in a fresh clone ({took}s): {summary}{where}\n{tail}"
    blocks: list[str] = []
    tests: list[str] = []
    for name, original in steps:
        log = original
        text = _step_log(original, output)
        if root is not None:
            root.mkdir(parents=True, exist_ok=True)
            kept = root / (re.sub(r"[^\w.-]", "_", name) + ".log")
            kept.write_text(text, encoding="utf-8")
            log = str(kept)
        tests += [line.strip() for line in _TEST_ID.findall(text)]
        where = f" (log {log.strip()})" if log else ""
        blocks.append(f"--- {name}{where}\n" + "\n".join(_tail(text)))
    first_log = str(root / (re.sub(r"[^\w.-]", "_", steps[0][0]) + ".log")) if root is not None else steps[0][1]
    where = f" (log: {first_log})" if first_log else ""
    names = ", ".join(name for name, _ in steps)
    summary = _summary(tests, _tail(_step_log(steps[0][1], output)), cause_of(done))
    return f"`just check` step {names} fails in a fresh clone ({took}s): {summary}{where}\n" + "\n".join(blocks)
