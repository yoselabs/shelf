"""Bare `blueprint`: what the repo is, what `apply` would write, what is left, and the next command. It writes nothing.

State is read from the repo, never chosen (docs/missions/blueprint-next/cli-design.md): `new` has no blueprint config, `current` has
one and nothing to write, `stale` has one and the render differs from disk. The digest names the plan, so a write can be bound to it.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from blueprint import config, init, plan, render
from blueprint.model import Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run as audit_run
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.runner import Run

_DIGEST_LENGTH = 12
_NEXT = {
    "new": "blueprint init",  # until the apply command lands (shelf-nbmm.118)
    "stale": "blueprint gate render",  # until the apply command lands (shelf-nbmm.118)
}


@dataclass(frozen=True)
class Status:
    """What one read of the repo found."""

    state: str
    detected: tuple[str, ...]
    writes: tuple[str, ...]
    drift: tuple[str, ...]
    run: Run
    digest: str
    skipped_audit: int


def classify(*, has_state: bool, writes: Sequence[str], drift: Sequence[str]) -> str:
    """`new` without a blueprint config; with one, `stale` when anything would be written or differs, else `current`."""
    if not has_state:
        return "new"
    return "stale" if writes or drift else "current"


def _digest(state: str, writes: Sequence[str], drift: Sequence[str]) -> str:
    plan_text = json.dumps([state, sorted(writes), sorted(drift)])
    return hashlib.sha256(plan_text.encode("utf-8")).hexdigest()[:_DIGEST_LENGTH]


def _git(repo: Path) -> str:
    done = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    if done.returncode != 0:
        return "not a git repository"
    changed = [line for line in done.stdout.splitlines() if line.strip()]
    return "clean" if not changed else f"{len(changed)} changed file(s)"


def build(repo: Path, env: Mapping[str, str], *, audit: bool = False) -> Status:
    """Read the repo: detect, judge every checkpoint that applies, list what the render would change."""
    repo = repo.resolve()
    result = (run_audit if audit else audit_run)(repo, env=dict(env))
    profile = detect(repo, load_state(repo))
    files = dict(profile.stack_files)
    named = [f"{stack} ({files.get(stack, 'declared')})" for stack in profile.stacks]
    detected = ["stacks: " + (", ".join(named) or "none: declare one in .config/blueprint.toml")]
    folders = ", ".join(f"{folder} ({stack})" for stack, folder in profile.stack_folders)
    detected.append(f"services: {folders or 'none'}")
    detected.append(f"git: {_git(repo)}")
    detected.append(f"exceptions in effect: {len(result.overrides)}")
    writes = init.plan_steps(repo, profile.stacks, env, hooks=True, beads=False) if profile.stacks else []
    drift = render.drift(repo)
    state = classify(has_state=bool(config.state_files(repo)), writes=writes, drift=drift)
    return Status(state, tuple(detected), tuple(writes), tuple(drift), result, _digest(state, writes, drift), result.skipped_audit)


def _not_run(found: Status) -> str:
    rows = found.run.rows
    passed = sum(r.verdict is Verdict.PASSING for r in rows)
    failing = sum(r.verdict.is_bad for r in rows)
    unchecked = sum(r.verdict is Verdict.NOT_CHECKED for r in rows)
    unrun = unchecked + found.skipped_audit
    return f"{passed} pass, {failing} fail, {unrun} not run ({found.skipped_audit} audit-only, {unchecked} not checked)"


def text(found: Status) -> str:
    """The report: State, Detected, Plan, Not run, Next, in that order."""
    out = [f"State: {found.state}", "", "Detected:"]
    out += [f"  {line}" for line in found.detected]
    out += ["", "Plan:"]
    out += [f"  would write: {step}" for step in found.writes]
    out += [f"  would change:{line}" if line.startswith(" ") else f"  would change: {line}" for line in found.drift]
    if not found.writes and not found.drift:
        out.append("  nothing to write")
    grouped = plan.groups(found.run)
    for kind, rows in grouped.items():
        if rows:
            out.append(f"  {kind.value} ({len(rows)}):")
            out += [f"    {r.id}: {r.remediation or r.evidence}" for r in rows]
    out += ["", f"Not run: {_not_run(found)}", ""]
    nxt = _NEXT.get(found.state)
    out.append(f"Next: {nxt} (plan {found.digest})" if nxt else "Next: nothing to write")
    return "\n".join(out)


def as_json(found: Status) -> str:
    """The same report for agents."""
    return json.dumps(
        {
            "state": found.state,
            "detected": list(found.detected),
            "writes": list(found.writes),
            "drift": list(found.drift),
            "digest": found.digest,
            "not_run": _not_run(found),
        },
        indent=2,
    )


def command(repo: Path, env: Mapping[str, str], *, audit: bool, as_json_: bool) -> int:
    """Print the report; 0 when current and nothing fails, else 1."""
    found = build(repo, env, audit=audit)
    sys.stdout.write((as_json(found) if as_json_ else text(found)) + "\n")
    bad = any(r.verdict.is_bad for r in found.run.rows)
    return 1 if found.state != "current" or bad else 0
