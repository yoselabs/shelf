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
from datetime import date
from typing import TYPE_CHECKING

from blueprint import apply as row_fixes
from blueprint import config, init, plan, render, report, upgrade
from blueprint.model import Verdict
from blueprint.profile import detect, load_state
from blueprint.runner import run as audit_run
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.profile import Profile
    from blueprint.runner import Run

_DIGEST_LENGTH = 12
_WRITES = ("new", "stale")  # the states `blueprint apply` has something to write for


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
    diffs: tuple[tuple[str, str], ...] = ()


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


def _facts(repo: Path, env: Mapping[str, str], result: Run) -> tuple[Profile, list[str], list[str], str, dict[str, str]]:
    """The profile, what would be written, what differs from the render, and the state: the plan the digest names."""
    loaded = load_state(repo)
    profile = detect(repo, loaded)
    setup = loaded.settings
    writes = init.plan_steps(repo, profile.stacks, env, hooks=not setup.no_hooks, beads=setup.beads) if profile.stacks else []
    drift = render.drift(repo)
    pins = upgrade.pending(repo, env)
    if isinstance(pins, tuple):
        writes = [*writes, f"shelf pins to {pins[1]} (migration {pins[0]})"]
    elif pins is not None:
        drift = [*drift, f"shelf pins: cannot be read: {pins}"]
    diffs = row_fixes.fixes(repo, env, result.rows)
    writes = [*writes, *(f"fix {row_id} [{_digest('', [diff], [])[:8]}]" for row_id, diff in diffs.items())]
    state = classify(has_state=bool(config.state_files(repo)), writes=writes, drift=drift)
    return profile, writes, drift, state, diffs


def build(repo: Path, env: Mapping[str, str], result: Run) -> Status:
    """Read the repo: detect, take the judged rows `result`, list what the render would change."""
    repo = repo.resolve()
    profile, writes, drift, state, diffs = _facts(repo, env, result)
    files = dict(profile.stack_files)
    named = [f"{stack} ({files.get(stack, 'declared')})" for stack in profile.stacks]
    detected = ["stacks: " + (", ".join(named) or "none: declare one in .config/blueprint.toml")]
    folders = ", ".join(f"{folder} ({stack})" for stack, folder in profile.stack_folders)
    detected.append(f"services: {folders or 'none'}")
    detected.append(f"git: {_git(repo)}")
    detected.append(f"exceptions in effect: {len(result.overrides)}")
    setup = load_state(repo).settings
    detected += init.setup_notes(repo, env, hooks=not setup.no_hooks, beads=setup.beads)
    return Status(
        state,
        tuple(detected),
        tuple(writes),
        tuple(drift),
        result,
        _digest(state, writes, drift),
        result.skipped_audit,
        tuple(diffs.items()),
    )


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
    for row_id, diff in found.diffs:
        out += [f"  fix {row_id}:", *(f"    {line}" for line in diff.splitlines())]
    if not found.writes and not found.drift:
        out.append("  nothing to write")
    grouped = plan.groups(found.run)
    for kind, rows in grouped.items():
        if rows:
            out.append(f"  {kind.value} ({len(rows)}):")
            out += [f"    {r.id}: {r.remediation or r.evidence}" for r in rows]
    out += ["", f"Not run: {_not_run(found)}", ""]
    out.append(f"Next: blueprint apply --approve {found.digest}" if found.state in _WRITES else "Next: nothing to write")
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


def command(repo: Path, env: Mapping[str, str], *, audit: bool, as_json_: bool, concern: str | None, write: bool) -> int:
    """Print the report; 0 when current and nothing fails, else 1."""
    root = repo.resolve()
    found = build(root, env, (run_audit if audit else audit_run)(root, concern=concern, env=dict(env)))
    sys.stdout.write((as_json(found) if as_json_ else text(found)) + "\n")
    if write:
        saved = report.write_concern if concern else report.write
        for path in saved(found.run, root, date.today()):  # noqa: DTZ011 -- a report date, the owner's calendar
            sys.stderr.write(f"wrote {path}\n")
    bad = any(r.verdict.is_bad for r in found.run.rows)
    return 1 if found.state != "current" or bad else 0


_OWNED = (".config/blueprint/", "docs/agents/")
_EDITED_MARKS = ("edited by hand", "hand-written")


def _uncommitted(repo: Path) -> list[str]:
    """Tracked files `apply` may overwrite wholesale that hold uncommitted changes: the owner's work, not blueprint's."""
    done = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no", "--", *_OWNED],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    return [line[3:] for line in done.stdout.splitlines() if line.strip()] if done.returncode == 0 else []


def _taken(drift: Sequence[str]) -> frozenset[str]:
    """The agent docs the plan shows as edited by hand: the digest was read with them, so `apply` may overwrite them."""
    lines = [line.strip() for line in drift]
    return frozenset(
        line.split(":", 1)[0] for line in lines if line.startswith("docs/agents/") and any(mark in line for mark in _EDITED_MARKS)
    )


def _run_fixes(repo: Path, env: Mapping[str, str], diffs: Mapping[str, str]) -> int:
    """Run each row's install fix the plan listed; 1 at the first that was not made."""
    for row_id in diffs:
        fixed = row_fixes.apply(repo, row_id, yes=True, env=env)
        sys.stdout.write(f"apply: {row_id}: {fixed.message}\n")
        if not fixed.applied:
            return 1
    return 0


def _write_plan(repo: Path, env: Mapping[str, str], drift: Sequence[str], diffs: Mapping[str, str]) -> int:
    """The three writes of a plan, in order: shelf pins, files, row fixes. 0, or the first non-zero exit."""
    pins = upgrade.pending(repo, env)
    if isinstance(pins, tuple):  # first: the migration wants the manifests as committed, the file writes below edit them
        moved = upgrade.command(repo, pins[0], as_json=False, no_git_check=False, env=env)
        if moved:
            return moved
    written = init.write_plan(repo, env, _taken(drift), None)
    if isinstance(written, int):
        return written
    sys.stdout.write("apply: wrote " + (", ".join(written) if written else "nothing") + "\n")
    return _run_fixes(repo, env, diffs)


def apply(repo: Path, env: Mapping[str, str], digest: str) -> int:
    """Write exactly the plan `digest` names; 2 when the plan changed since it was read or uncommitted work is in the way."""
    repo = repo.resolve()
    judged = audit_run(repo, env=dict(env))
    _, writes, drift, state, diffs = _facts(repo, env, judged)
    now = _digest(state, writes, drift)
    if digest != now:
        sys.stderr.write(
            f"apply: the plan changed since it was read (you approved {digest}, it is now {now}); run `blueprint` and read it again\n"
        )
        return 2
    if state == "current":
        sys.stdout.write("apply: nothing to write\n")
        return 0
    if dirty := _uncommitted(repo):
        sys.stderr.write(
            f"apply: uncommitted changes in files it would overwrite: {', '.join(dirty)}; commit or stash them, then run it again\n"
        )
        return 2
    if failed := _write_plan(repo, env, drift, diffs):
        return failed
    sys.stdout.write("\n")
    return command(repo, env, audit=False, as_json_=False, concern=None, write=False)
