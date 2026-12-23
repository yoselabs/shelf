"""What a red `just check` in a fresh clone said: the failed steps, their failing tests, their logs' tails and paths that stay.

gate-runner's compact output is `FAIL NAME (exit N) Ns | log PATH` per failed step (`gate_runner.compact`). The first line of the
evidence stands alone: apply's closing line and the consumer replay keep nothing else."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import subprocess

_FAILED_STEP = re.compile(r"^FAIL (?P<name>.+?) \(exit -?\d+\) \S+s \|(?: log (?P<log>.+))?", re.MULTILINE)
_TEST_ID = re.compile(r"^(?:FAILED|not ok) .+$", re.MULTILINE)  # pytest's short summary, bats' TAP
# The runner's own trailer (`make: *** [check] Error 2`, "error: Recipe `lint` failed on line 9 ...") names no cause, nor does the
# line of steps that passed before a later recipe failed.
_RUNNER_LINE = re.compile(r"^(?:error: [Rr]ecipe `|gate ok: )")
_FAILED_RECIPE = re.compile(r"^error: [Rr]ecipe `([^`]+)` failed", re.MULTILINE)
TAIL_LINES = 20  # lines of a failing step's log the row shows
NAMED_TESTS = 3  # failing tests the first line names; the tails hold the rest
_LINE_CUT = 200


def cause_of(done: subprocess.CompletedProcess[str]) -> str:
    """The last line of the failing run's output that the runner did not write itself; stderr first, it carries the error."""
    for stream in (done.stderr, done.stdout):
        lines = [line.strip() for line in stream.splitlines() if line.strip() and not _RUNNER_LINE.match(line.strip())]
        if lines:
            return lines[-1]
    return "no output"


def clone_log_root(repo: Path) -> Path | None:
    """Where the clone's gate keeps its logs: under the repo's common git dir, so a path printed after the throwaway clone (and a
    throwaway worktree being audited) is deleted still opens. None when the repo has no git dir to keep them in. Read from the files:
    no subprocess."""
    git_dir = repo / ".git"
    if git_dir.is_file():  # a linked worktree: `.git` is a pointer file, `gitdir: <path>`
        git_dir = (repo / git_dir.read_text(encoding="utf-8").strip().removeprefix("gitdir:").strip()).resolve()
    if not git_dir.is_dir():
        return None
    shared = git_dir / "commondir"  # a linked worktree's private git dir names the repo's own
    if shared.is_file():
        git_dir = (git_dir / shared.read_text(encoding="utf-8").strip()).resolve()
    root = git_dir / "gate-logs" / "blueprint-verify"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _tail(text: str) -> list[str]:
    lines = [line[:_LINE_CUT] for line in text.splitlines() if line.strip() and not _RUNNER_LINE.match(line.strip())]
    return lines[-TAIL_LINES:]


def _summary(tests: list[str], tail: list[str], fallback: str) -> str:
    """The failing tests when the logs name any, else the last line of the log."""
    if not tests:
        return tail[-1] if tail else fallback
    more = f" (and {len(tests) - NAMED_TESTS} more)" if len(tests) > NAMED_TESTS else ""
    return "; ".join(line[:_LINE_CUT] for line in tests[:NAMED_TESTS]) + more


def _step_log(log: str | None, output: str) -> str:
    """The failed step's own log; the gate's output when it named none or the file is gone."""
    path = Path(log.strip()) if log else None
    if path is None or not path.is_file():
        return output
    return path.read_text(encoding="utf-8", errors="replace")  # lossy-ok: display: a log tail


def red_gate_evidence(done: subprocess.CompletedProcess[str], took: int, root: Path | None) -> str:
    """The evidence of a red clone gate: one line naming step, failing tests and log, then each failed step's log tail."""
    output = f"{done.stdout}\n{done.stderr}"
    steps = [(found["name"], found["log"]) for found in _FAILED_STEP.finditer(output)]
    if not steps:
        # No step named (a plain justfile, a crash before the steps): keep the whole output, it is the only log there is.
        kept = root / "clone-check.log" if root is not None else None
        if kept is not None:
            kept.write_text(output, encoding="utf-8")
        where = f" (log: {kept})" if kept is not None else ""
        recipes = [name for name in _FAILED_RECIPE.findall(output) if name != "check"]
        recipe = f"recipe {recipes[-1]} " if recipes else ""
        summary = _summary([line.strip() for line in _TEST_ID.findall(output)], [], cause_of(done))
        tail = "\n".join(_tail(done.stdout) + _tail(done.stderr))  # each stream's own: the failing suite writes to one of them
        return f"`just check` {recipe}fails in a fresh clone ({took}s): {summary}{where}\n{tail}"
    blocks: list[str] = []
    tests: list[str] = []
    for name, log in steps:
        text = _step_log(log, output)
        tests += [line.strip() for line in _TEST_ID.findall(text)]
        where = f" (log {log.strip()})" if log else ""
        blocks.append(f"--- {name}{where}\n" + "\n".join(_tail(text)))
    first_log = next((log.strip() for _, log in steps if log), "")
    where = f" (log: {first_log})" if first_log else ""
    names = ", ".join(name for name, _ in steps)
    summary = _summary(tests, _tail(_step_log(steps[0][1], output)), cause_of(done))
    return f"`just check` step {names} fails in a fresh clone ({took}s): {summary}{where}\n" + "\n".join(blocks)
