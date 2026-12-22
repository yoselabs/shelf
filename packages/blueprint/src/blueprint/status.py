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
from blueprint import (
    apply_write,
    config,
    exceptions_table,
    init,
    mise_trust,
    owner_rows,
    pinned_render,
    plan,
    predicted,
    progress,
    reconcile,
    render,
    report,
    tally,
    template,
    upgrade,
)
from blueprint.profile import detect, load_state
from blueprint.rendered_header import LEGACY_PART
from blueprint.runner import run as audit_run
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.profile import Profile
    from blueprint.runner import Row, Run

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
    reconciles: tuple[tuple[str, str], ...] = ()
    cards: tuple[tuple[str, str], ...] = ()  # owner row id -> its card (`owner_rows`): the finding, the options, where the yes is kept
    exceptions: tuple[exceptions_table.Entry, ...] = ()  # overrides, waivers, declared facts, ratchet baselines: live or dead
    fallback: str = ""  # why the pinned engine did not judge the render ("" when it did): the verdict is then not the gate's


def classify(*, has_state: bool, writes: Sequence[str], drift: Sequence[str], failing: Sequence[str] = ()) -> str:
    """`new` without a blueprint config; with one, `stale` when anything would be written or differs, `failing` when nothing would
    be written but a row still fails (an auto, agent or owner item is open), else `current`."""
    if not has_state:
        return "new"
    if writes or drift:
        return "stale"
    return "failing" if failing else "current"


def _digest(state: str, writes: Sequence[str], drift: Sequence[str]) -> str:
    """Blocked lines are not in it: apply cannot perform them, so approving the plan never approves them."""
    plan_text = json.dumps([state, sorted(writes), sorted(line for line in drift if not _blocked(line)), template.identity()])
    return hashlib.sha256(plan_text.encode("utf-8")).hexdigest()[:_DIGEST_LENGTH]


def _git(repo: Path) -> str:
    done = subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False, timeout=60)
    if done.returncode != 0:
        return "not a git repository"
    changed = [line for line in done.stdout.splitlines() if line.strip()]
    return "clean" if not changed else f"{len(changed)} changed file(s)"


def _reconciled(line: str, names: Sequence[str]) -> bool:
    return any(line.strip().startswith((f"{name}: {LEGACY_PART}", f"{name}: legacy header")) for name in names)


@dataclass(frozen=True)
class Verdict:
    """The two facts the plan is built on, read once per plan: the shelf-pin migration still needed, and what differs from the render."""

    pins: tuple[str, str] | str | None
    drift: tuple[str, ...]
    fallback: str = ""


def render_verdict(repo: Path, env: Mapping[str, str]) -> Verdict:
    """The engine that renders is the engine that judges (shelf-nbmm.164): a repo whose pin is current is rendered, by apply, with the
    pinned blueprint, so the pinned one says what differs. A repo whose pin apply will move is rendered by the engine that runs."""
    pins = upgrade.pending(repo, env)
    if isinstance(pins, tuple):
        return Verdict(pins, tuple(render.drift(repo)))
    judged_ = pinned_render.judge(repo, env)
    return Verdict(pins, tuple(judged_.lines), judged_.fallback)


def _facts(
    repo: Path, env: Mapping[str, str], result: Run, fixable: Sequence[Row], verdict: Verdict
) -> tuple[Profile, list[str], list[str], str, dict[str, str], dict[str, str]]:
    """The profile, what would be written, what differs from the render, the state and the diffs: the plan the digest names."""
    loaded = load_state(repo)
    profile = detect(repo, loaded)
    setup = loaded.settings
    writes = (
        init.plan_steps(repo, profile.stacks, env, hooks=not setup.no_hooks, beads=setup.beads, drift=verdict.drift)
        if profile.stacks
        else []
    )
    legacy = reconcile.candidates(repo)  # a plan item with a diff, not drift: apply deletes the part, then renders it
    writes = [*writes, *(f"reconcile legacy part {name} [{_digest('', [diff], [])[:8]}]" for name, diff in legacy.items())]
    pins = verdict.pins
    drift = [line for line in verdict.drift if not _reconciled(line, list(legacy))]
    if isinstance(pins, tuple):
        writes = [*writes, f"shelf pins to {pins[1]} (migration {pins[0]})"]
    elif pins is not None:
        drift = [*drift, f"shelf pins: cannot be read: {pins}"]
    diffs = row_fixes.fixes(repo, env, fixable)
    writes = [*writes, *(f"fix {row_id} [{_digest('', [diff], [])[:8]}]" for row_id, diff in diffs.items())]
    failing = [row.id for row in result.rows if tally.fails_exit(row)]
    state = classify(has_state=bool(config.state_files(repo)), writes=writes, drift=drift, failing=failing)
    return profile, writes, drift, state, diffs, legacy


def build(repo: Path, env: Mapping[str, str], result: Run, fixable: Sequence[Row] | None = None, verdict: Verdict | None = None) -> Status:
    """Read the repo: detect, take the judged rows `result`, list what the render would change. `fixable`: the rows whose fixes
    apply runs (default: all of `result`); `verdict`: the pins and the render drift, read here when the caller has not."""
    repo = repo.resolve()
    verdict = verdict or render_verdict(repo, env)
    profile, writes, drift, state, diffs, legacy = _facts(repo, env, result, result.rows if fixable is None else fixable, verdict)
    files = dict(profile.stack_files)
    named = [f"{stack} ({files.get(stack, 'declared')})" for stack in profile.stacks]
    detected = ["stacks: " + (", ".join(named) or "none: declare one in .config/blueprint.toml")]
    folders = ", ".join(f"{folder} ({stack})" for stack, folder in profile.stack_folders)
    detected.append(f"services: {folders or 'none'}")
    detected.append(f"git: {_git(repo)}")
    loaded = load_state(repo)
    table = exceptions_table.build(repo, loaded, result, date.today())  # noqa: DTZ011 -- a calendar date in the owner's zone
    detected.append(f"exceptions in effect: {exceptions_table.count(table)}")
    setup = loaded.settings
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
        tuple((f"reconcile {name}", diff) for name, diff in legacy.items()),
        tuple(owner_rows.cards(repo, env, result.rows).items()),
        table,
        verdict.fallback,
    )


def text(found: Status) -> str:
    """The report: State, Detected, Plan, Not run, Next, in that order."""
    engine = f" (the render was judged by the running engine, not the pinned one: {found.fallback})" if found.fallback else ""
    out = [f"State: {found.state}{engine}", "", "Detected:"]
    out += [f"  {line}" for line in found.detected]
    if found.exceptions:
        out += ["", "Exceptions:", *(f"  {line}" for line in exceptions_table.lines(found.exceptions))]
    out += ["", "Plan:"]
    out += [f"  would write: {step}" for step in found.writes]
    out += [f"  blocked: {line.strip()}" if _blocked(line) else f"  would change: {line.strip()}" for line in found.drift]
    if found.reconciles:
        out.append("  (the rows below are judged on the repo as this plan would leave it)")
    for label, diff in found.reconciles:
        out += [f"  {label}:", *(f"    {line}" for line in diff.splitlines())]
    for row_id, diff in found.diffs:
        out += [f"  fix {row_id}:", *(f"    {line}" for line in diff.splitlines())]
    if not found.writes and not found.drift:
        out.append("  nothing to write")
    grouped = plan.groups(found.run)
    for kind, rows in grouped.items():
        if rows:
            out.append(f"  {kind.value} ({len(rows)}):")
            card = dict(found.cards)
            for r in rows:
                out += (
                    [f"    {line}" for line in card[r.id].splitlines()] if r.id in card else [f"    {r.id}: {r.remediation or r.evidence}"]
                )
    out += ["", f"Not run: {tally.line(found.run)}", f"Digest: {found.digest}", _next(found)]
    return "\n".join(out)


def _blocked(line: str) -> bool:
    """A drift line apply cannot perform: a part with no provenance and no git copy, an edited one, a shelf pin that cannot move."""
    return "reconcile then render" in line or line.lstrip().startswith("shelf pins: cannot be read")


def _pin_blocked(line: str) -> bool:
    """A shelf-pin move that is blocked: apply refuses as a whole, since a write with the engine of a pin that did not move is false."""
    return line.lstrip().startswith("shelf pins: cannot be read: blocked ")


def _next(found: Status) -> str:
    if stuck := [line.strip() for line in found.drift if _blocked(line)]:
        if any(_pin_blocked(line) for line in found.drift):
            return f"Next: blocked: {'; '.join(stuck)}; take that step, then run `blueprint` again (apply is refused until then)"
        # The digest excludes the blocked lines, so approving it writes the rest and never the blocked ones.
        rest = bool(found.writes) or len(stuck) < len(found.drift)
        meanwhile = f"; `blueprint apply --approve {found.digest}` writes the rest meanwhile" if rest else ""
        return f"Next: blocked: {'; '.join(stuck)}; take that step, then run `blueprint` again{meanwhile}"
    if found.state in _WRITES:
        return f"Next: blueprint apply --approve {found.digest}"  # == _next_command
    if found.state == "failing":
        open_rows = [row for row in found.run.rows if tally.fails_exit(row)]
        return f"Next: nothing to write; {len(open_rows)} failing row(s) are listed under Plan, each for its fixer"
    return "Next: nothing to write"


def _next_command(found: Status) -> str | None:
    """The exact command the Next line names, or None when the state has none to run."""
    if any(_blocked(line) for line in found.drift):
        return "blueprint"
    return f"blueprint apply --approve {found.digest}" if found.state in _WRITES else None


def as_json(found: Status) -> str:
    """The same report for agents."""
    return json.dumps(
        {
            "state": found.state,
            "detected": list(found.detected),
            "writes": list(found.writes),
            "drift": list(found.drift),
            "exceptions": [
                {
                    "kind": e.kind,
                    "id": e.id,
                    "scope": e.scope,
                    "decided_by": e.decided_by,
                    "until": e.until and e.until.isoformat(),
                    "live": e.live,
                    "why": e.why,
                }
                for e in found.exceptions
            ],
            "digest": found.digest,
            "next": _next_command(found),
            "engine_fallback": found.fallback,
            "not_run": tally.line(found.run),
        },
        indent=2,
    )


def judged(repo: Path, env: Mapping[str, str], *, audit: bool, concern: str | None, verdict: Verdict | None = None) -> predicted.Planned:
    """The rows of the plan: judged on the repo as `apply` would leave it, so the plan after the apply lists the same rows."""
    judge_at = run_audit if audit else audit_run
    drift = (verdict or render_verdict(repo, env)).drift
    return predicted.judge(repo, env, _taken(drift), drift, lambda at, memory: judge_at(at, concern=concern, env=dict(env), memory=memory))


def command(
    repo: Path,
    env: Mapping[str, str],
    *,
    audit: bool,
    as_json_: bool,
    concern: str | None,
    write: bool,
    ledger: dict[str, float] | None = None,
) -> int:
    """Print the report; 0 when current and nothing fails, else 1. `ledger` takes the seconds of its stages."""
    return _reported(repo, env, audit=audit, as_json_=as_json_, concern=concern, write=write, ledger=ledger)[0]


def _reported(
    repo: Path,
    env: Mapping[str, str],
    *,
    audit: bool,
    as_json_: bool,
    concern: str | None,
    write: bool,
    ledger: dict[str, float] | None = None,
) -> tuple[int, int]:
    """`command`, and how many rows are left: the failing rows, the writes and the drift the report lists."""
    root = repo.resolve()
    if line := mise_trust.diagnosis(root, env):  # before any shim call: the audit runs uv, just and bd, which refuse with raw mise errors
        sys.stderr.write(f"blueprint: {line}\n")
        return mise_trust.EXIT, 0
    sink = None if as_json_ else sys.stderr
    with progress.stage("audit", sink, ledger):
        verdict = render_verdict(root, env)
        planned = judged(root, env, audit=audit, concern=concern, verdict=verdict)
    with progress.stage("plan", sink, ledger):
        found = build(root, env, planned.run, planned.fixable, verdict)
    sys.stdout.write((as_json(found) if as_json_ else text(found)) + "\n")
    if write:
        saved = report.write_concern if concern else report.write
        for path in saved(found.run, root, date.today()):  # noqa: DTZ011 -- a report date, the owner's calendar
            sys.stderr.write(f"wrote {path}\n")
    bad = sum(tally.fails_exit(r) for r in found.run.rows)
    unjudged = bool(found.fallback)  # the verdict is not the gate's: never a clean exit (shelf-nbmm.221.7)
    return (1 if found.state != "current" or bad or unjudged else 0), bad + len(found.writes) + len(found.drift)


_OWNED = (".config/blueprint/", "docs/agents/")
_EDITED_MARKS = ("edited by hand", "hand-written")


def _drift_names(drift: Sequence[str], name: str) -> bool:
    return any(name in line for line in drift)


def _uncommitted(repo: Path, drift: Sequence[str]) -> list[str]:
    """Tracked files `apply` may overwrite wholesale that hold uncommitted changes: the owner's work, not blueprint's. A changed file
    the render no longer differs from (an earlier apply wrote it) is not the owner's: `drift` is the plan's, judged by the engine
    that renders."""
    done = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no", "--", *_OWNED],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if done.returncode != 0:
        return []
    dirty = [line[3:] for line in done.stdout.splitlines() if line.strip()]
    return [name for name in dirty if _drift_names(drift, name)]


def _taken(drift: Sequence[str]) -> frozenset[str]:
    """The agent docs the plan shows as edited by hand: the digest was read with them, so `apply` may overwrite them."""
    lines = [line.strip() for line in drift]
    return frozenset(
        line.split(":", 1)[0] for line in lines if line.startswith("docs/agents/") and any(mark in line for mark in _EDITED_MARKS)
    )


def apply(repo: Path, env: Mapping[str, str], digest: str) -> int:
    """Write exactly the plan `digest` names; 2 when the plan changed since it was read or uncommitted work is in the way."""
    repo = repo.resolve()
    if line := mise_trust.diagnosis(repo, env):
        sys.stderr.write(f"apply: {line}\napply: nothing written\n")
        return mise_trust.EXIT
    err = sys.stderr
    ledger: dict[str, float] = {}
    with progress.stage("audit", err, ledger):
        verdict = render_verdict(repo, env)
        planned = judged(repo, env, audit=False, concern=None, verdict=verdict)
    with progress.stage("plan", err, ledger):
        _, writes, drift, state, diffs, _ = _facts(repo, env, planned.run, planned.fixable, verdict)
    now = _digest(state, writes, drift)
    if digest != now:
        sys.stderr.write(
            f"apply: the plan changed since it was read (you approved {digest}, it is now {now}); run `blueprint` and read it again\n"
            "apply: nothing written\n"
        )
        return 2
    if stuck := [line.strip() for line in drift if _pin_blocked(line)]:
        sys.stderr.write(f"apply: refused as a whole: {'; '.join(stuck)}\napply: nothing written\n")
        return 2
    if state not in _WRITES or not (writes or [line for line in drift if not _blocked(line)]):
        sys.stdout.write(f"apply: nothing to write (plan {digest})\n")
        sys.stdout.write("apply: nothing written\n")
        return 1 if state == "failing" else 0
    if dirty := _uncommitted(repo, drift):
        sys.stderr.write(
            f"apply: uncommitted changes in files it would overwrite: {', '.join(dirty)}; commit or stash them, then run "
            f"`blueprint apply --approve {digest}` again\napply: nothing written\n"
        )
        return 2
    applied = apply_write.write_plan(repo, env, _taken(drift), diffs, ledger)
    failed, left = applied.code, 0
    if applied.written:
        sys.stdout.write("\n")
        again, left = _reported(repo, env, audit=False, as_json_=False, concern=None, write=False, ledger=ledger)  # judges again
        failed = failed or again
    sys.stdout.write(f"apply: time per stage: {progress.spent(ledger)}\n{apply_write.closing(applied, left)}\n")
    return failed
