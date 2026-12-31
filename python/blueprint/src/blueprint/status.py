from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING

from blueprint import (
    agents_adoption,
    apply_write,
    config,
    exceptions_table,
    floor_adoption,
    floor_pins,
    gate_dependencies,
    image_apply,
    init,
    mise_trust,
    node_output_evidence,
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
    verification,
)
from blueprint import apply as row_fixes
from blueprint.concerns.gate.gate_clone_output import clone_log_root
from blueprint.concerns.node import biome_hook as biome_hook_proposal
from blueprint.model_walk import walk_cache
from blueprint.profile import detect, load_state
from blueprint.rendered_header import LEGACY_PART
from blueprint.runner import run as audit_run
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from blueprint.model import Profile
    from blueprint.tally import Row, Run

_DIGEST_LENGTH = 12
_AUDIT_PREFIX = "audit-"
_WRITES = ("new", "stale")


@dataclass(frozen=True)
class Status:
    state: str
    detected: tuple[str, ...]
    writes: tuple[str, ...]
    drift: tuple[str, ...]
    run: Run
    digest: str
    skipped_audit: int
    diffs: tuple[tuple[str, str], ...] = ()
    reconciles: tuple[tuple[str, str], ...] = ()
    cards: tuple[tuple[str, str], ...] = ()
    exceptions: tuple[exceptions_table.Entry, ...] = ()
    fallback: str = ""
    offers: tuple[str, ...] = ()


def classify(*, has_state: bool, writes: Sequence[str], drift: Sequence[str], failing: Sequence[str] = ()) -> str:
    if not has_state:
        return "new"
    if writes or drift:
        return "stale"
    return "failing" if failing else "current"


def _digest(state: str, writes: Sequence[str], drift: Sequence[str]) -> str:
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
    pins: tuple[str, str] | str | None
    drift: tuple[str, ...]
    fallback: str = ""


def render_verdict(repo: Path, env: Mapping[str, str]) -> Verdict:
    pins = upgrade.pending(repo, env)
    if isinstance(pins, tuple):
        return Verdict(pins, tuple(render.drift(repo)))
    judged_ = pinned_render.judge(repo, env)
    return Verdict(pins, tuple(judged_.lines), judged_.fallback)


@walk_cache()
def _facts(
    repo: Path, env: Mapping[str, str], result: Run, fixable: Sequence[Row], verdict: Verdict
) -> tuple[Profile, list[str], list[str], str, dict[str, str], dict[str, str]]:
    loaded = load_state(repo)
    profile = detect(repo, loaded)
    setup = loaded.settings
    writes = (
        init.plan_steps(repo, profile.stacks, env, hooks=not setup.no_hooks, beads=setup.beads, drift=verdict.drift)
        if profile.stacks
        else []
    )
    dependency_diffs = {f"dev dependencies in {name}": diff for name, diff in gate_dependencies.diffs(repo).items()}
    writes = [f"{step} [{_digest('', [dependency_diffs[step]], [])}]" if step in dependency_diffs else step for step in writes]
    writes += [step for step in (floor_pins.compose_plan(repo), image_apply.plan(repo)) if step]
    legacy = reconcile.candidates(repo)
    writes = [*writes, *(f"reconcile legacy part {name} [{_digest('', [diff], [])[:8]}]" for name, diff in legacy.items())]
    pins = verdict.pins
    drift = [line for line in verdict.drift if not _reconciled(line, list(legacy))]
    drift += [step for step in node_output_evidence.plan(repo) if step.startswith("refuse ")]
    if isinstance(pins, tuple):
        writes = [*writes, f"shelf pins to {pins[1]} (migration {pins[0]})"]
    elif pins is not None:
        drift = [*drift, f"shelf pins: cannot be read: {pins}"]
    diffs = row_fixes.fixes(repo, env, fixable)
    writes = [*writes, *(f"fix {row_id} [{_digest('', [diff], [])[:8]}]" for row_id, diff in diffs.items())]
    writes += [
        f"{step} [{_digest('', [deletion.before.decode() + chr(0) + deletion.after.decode()], [])[:8]}]"
        for deletion in (*result.waiver_deletions, *result.allow_deletions)
        for step in deletion.steps
    ]
    failing = [row.id for row in result.rows if tally.fails_exit(row)]
    if result.exit_code or verdict.fallback:
        failing.append("audit could not pass")
    required = [step for step in writes if not step.startswith(f"fix {agents_adoption.ID} [")]
    state = classify(has_state=bool(config.state_files(repo)), writes=required, drift=drift, failing=failing)
    return profile, writes, drift, state, diffs, legacy


def build(repo: Path, env: Mapping[str, str], result: Run, fixable: Sequence[Row] | None = None, verdict: Verdict | None = None) -> Status:
    repo = repo.resolve()
    verdict = verdict or render_verdict(repo, env)
    with walk_cache():
        return _build(repo, env, result, result.rows if fixable is None else fixable, verdict)


def _build(repo: Path, env: Mapping[str, str], result: Run, fixable: Sequence[Row], verdict: Verdict) -> Status:
    profile, writes, drift, state, diffs, legacy = _facts(repo, env, result, fixable, verdict)
    files = dict(profile.stack_files)
    named = [f"{stack} ({files.get(stack, 'declared')})" for stack in profile.stacks]
    detected = ["stacks: " + (", ".join(named) or "none: declare one in .config/blueprint.toml")]
    folders = ", ".join(f"{folder} ({stack})" for stack, folder in profile.stack_folders)
    detected.append(f"services: {folders or 'none'}")
    detected.append(f"git: {_git(repo)}")
    loaded = load_state(repo)
    table = exceptions_table.build(repo, loaded, result, date.today())  # noqa: DTZ011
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
        (
            *((f"dev dependencies in {name}", diff) for name, diff in gate_dependencies.diffs(repo).items()),
            *((f"reconcile {name}", diff) for name, diff in legacy.items()),
            *((f"delete unused waivers from {d.path}", d.diff) for d in result.waiver_deletions),
            *((f"delete redundant allow entries from {d.path}", d.diff) for d in result.allow_deletions),
        ),
        tuple(owner_rows.cards(repo, env, result.rows).items()),
        table,
        verdict.fallback,
        (*agents_adoption.proposal(repo)[1], *biome_hook_proposal.plan(repo)),
    )


def _diagnostics(run: Run) -> list[str]:
    sections = {
        "Notices": run.notices,
        "Problems": run.problems,
        "Not judged": tuple(f"{r.id}: {r.evidence}; {r.remediation}" for r in run.rows if r.verdict is tally.Verdict.NOT_CHECKED),
    }
    return [line for label, entries in sections.items() if entries for line in ("", f"{label}:", *(f"  {entry}" for entry in entries))]


def text(found: Status) -> str:
    engine = f" (the render was judged by the running engine, not the pinned one: {found.fallback})" if found.fallback else ""
    out = [f"State: {found.state}{engine}", "", "Detected:"]
    out += [f"  {line}" for line in found.detected]
    if found.exceptions:
        out += ["", "Exceptions:", *(f"  {line}" for line in exceptions_table.lines(found.exceptions))]
    out += _diagnostics(found.run)
    out += ["", "Plan:"]
    out += [f"  offer: {line}" for line in found.offers]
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
                    [f"    {line}" for line in card[r.id].splitlines()]
                    if r.id in card
                    else [f"    {r.id}: {r.evidence}" + (f"; {r.remediation}" if r.remediation else "")]
                )
    out += ["", f"Not run: {tally.line(found.run)}", f"Digest: {found.digest}", _next(found)]
    return "\n".join(out)


def _blocked(line: str) -> bool:
    return "reconcile then render" in line or line.lstrip().startswith(("shelf pins: cannot be read", "refuse build declaration"))


def _pin_blocked(line: str) -> bool:
    return line.lstrip().startswith("shelf pins: cannot be read: blocked ")


def _next(found: Status) -> str:
    if stuck := [line.strip() for line in found.drift if _blocked(line)]:
        if any(_pin_blocked(line) for line in found.drift):
            return f"Next: blocked: {'; '.join(stuck)}; take that step, then run `blueprint` again (apply is refused until then)"
        rest = bool(found.writes) or len(stuck) < len(found.drift)
        meanwhile = f"; `blueprint apply --approve {found.digest}` writes the rest meanwhile" if rest else ""
        return f"Next: blocked: {'; '.join(stuck)}; take that step, then run `blueprint` again{meanwhile}"
    if found.state in _WRITES or agents_adoption.ID in dict(found.diffs):
        optional = "optional: " if found.state not in _WRITES else ""
        return f"Next: {optional}blueprint apply --approve {found.digest}"
    if found.state == "failing":
        open_rows = [row for row in found.run.rows if tally.fails_exit(row)]
        return (
            f"Next: nothing to write; {len(open_rows)} failing row(s) are listed under Plan; "
            "resolve the reported failures, problems and unjudged checks, then rerun `blueprint`"
        )
    return "Next: nothing to write"


def _next_command(found: Status) -> str | None:
    if any(_blocked(line) for line in found.drift):
        return "blueprint"
    return f"blueprint apply --approve {found.digest}" if found.state in _WRITES or agents_adoption.ID in dict(found.diffs) else None


def as_json(found: Status) -> str:
    return json.dumps(
        {
            "state": found.state,
            "detected": list(found.detected),
            "writes": list(found.writes),
            "drift": list(found.drift),
            "offers": list(found.offers),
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
            **{key: value for key, value in json.loads(report.as_json(found.run)).items() if key in {"rows", "notices", "problems"}},
        },
        indent=2,
    )


def judged(repo: Path, env: Mapping[str, str], *, audit: bool, concern: str | None, verdict: Verdict | None = None) -> predicted.Planned:
    judge_at = run_audit if audit else audit_run
    drift = (verdict or render_verdict(repo, env)).drift
    if audit and (root := clone_log_root(repo)) is not None:
        env = {**env, "GATE_LOG_ROOT": str(root)}
    return predicted.judge(
        repo, env, _taken(repo, drift), drift, lambda at, seen, memory: judge_at(at, concern=concern, env=dict(seen), memory=memory)
    )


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
    root = repo.resolve()
    if line := mise_trust.diagnosis(root, env):
        sys.stderr.write(f"blueprint: {line}\n")
        return mise_trust.EXIT, 0
    sink = None if as_json_ else sys.stderr
    with progress.stage("audit", sink, ledger):
        verdict = render_verdict(root, env)
        planned = judged(root, env, audit=audit, concern=concern, verdict=verdict)
    with progress.stage("plan", sink, ledger):
        found = build(root, env, planned.run, planned.fixable, verdict)
        if audit:
            found = replace(found, digest=_AUDIT_PREFIX + found.digest)
    sys.stdout.write((as_json(found) if as_json_ else text(found)) + "\n")
    if write:
        saved = report.write_concern if concern else report.write
        for path in saved(found.run, root, date.today()):  # noqa: DTZ011
            sys.stderr.write(f"wrote {path}\n")
    bad = sum(tally.fails_exit(r) for r in found.run.rows)
    unjudged = bool(found.fallback)
    return (found.run.exit_code or (1 if found.state != "current" or bad or unjudged else 0)), bad + len(found.writes) + len(found.drift)


_OWNED = (".config/blueprint/", "docs/agents/")
_EDITED_MARKS = ("edited by hand", "hand-written")


def _drift_names(drift: Sequence[str], name: str) -> bool:
    return any(name in line for line in drift)


def _uncommitted(repo: Path, drift: Sequence[str], writes: Sequence[str]) -> list[str]:
    targets = (config.STATE_FILE,) if floor_adoption.MODULES_LABEL in writes or node_output_evidence.pending(repo) else ()
    done = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=no", "--", *_OWNED, *targets],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    if done.returncode != 0:
        return []
    dirty = [line[3:] for line in done.stdout.splitlines() if line.strip()]
    return [name for name in dirty if name in targets or _drift_names(drift, name)]


def _taken(repo: Path, drift: Sequence[str]) -> frozenset[str]:
    lines = [line.strip() for line in drift]
    taken = frozenset(
        line.split(":", 1)[0] for line in lines if line.startswith("docs/agents/") and any(mark in line for mark in _EDITED_MARKS)
    )
    return taken - frozenset(agents_adoption.conflicts(repo))


def _apply_refusal(repo: Path, env: Mapping[str, str], dirty: Sequence[str], row_ids: Sequence[str], digest: str) -> str:
    if dirty:
        return (
            f"uncommitted changes in files it would overwrite: {', '.join(dirty)}; commit or stash them, then run "
            f"`blueprint apply --approve {digest}` again"
        )
    try:
        return row_fixes.preflight(repo, env, row_ids)
    except ModuleNotFoundError as exc:
        return str(exc)


def _approval_failure(run: Run, approved: str, current: str) -> str:
    if verification.red_gate(run):
        return f"verification failed: {verification.clone_line(run)}"
    if approved != current:
        return f"the plan changed since it was read (you approved {approved}, it is now {current}); run `blueprint` and read it again\n"
    return ""


def apply(repo: Path, env: Mapping[str, str], digest: str) -> int:
    repo = repo.resolve()
    sys.stdout.write(biome_hook_proposal.pending(repo))
    if line := mise_trust.diagnosis(repo, env):
        sys.stderr.write(f"apply: {line}\napply: nothing written\n")
        return mise_trust.EXIT
    ledger: dict[str, float] = {}
    with progress.stage("audit", sys.stderr, ledger):
        verdict = render_verdict(repo, env)
        planned = judged(repo, env, audit=digest.startswith(_AUDIT_PREFIX), concern=None, verdict=verdict)
    with progress.stage("plan", sys.stderr, ledger):
        _, writes, drift, state, diffs, _ = _facts(repo, env, planned.run, planned.fixable, verdict)
    now = (_AUDIT_PREFIX if digest.startswith(_AUDIT_PREFIX) else "") + _digest(state, writes, drift)
    if refused := _approval_failure(planned.run, digest, now):
        sys.stderr.write(f"apply: {refused}apply: nothing written\n")
        return 2
    if stuck := [line.strip() for line in drift if _pin_blocked(line)]:
        sys.stderr.write(f"apply: refused as a whole: {'; '.join(stuck)}\napply: nothing written\n")
        return 2
    if not (writes or [line for line in drift if not _blocked(line)]):
        sys.stdout.write(f"apply: nothing to write (plan {digest})\n")
        sys.stdout.write("apply: nothing written\n")
        return 1 if state == "failing" else 0
    if refused := _apply_refusal(repo, env, _uncommitted(repo, drift, writes), list(diffs), digest):
        sys.stderr.write(f"apply: {refused}\napply: nothing written\n")
        return 2
    applied = apply_write.write_plan(
        repo, env, _taken(repo, drift), apply_write.Changes(diffs, planned.run.waiver_deletions, planned.run.allow_deletions), ledger
    )
    failed, left = applied.code, 0
    if applied.written:
        sys.stdout.write("\n")
        again, left = _reported(repo, applied.env or env, audit=False, as_json_=False, concern=None, write=False, ledger=ledger)
        failed = failed or again
    sys.stdout.write(f"apply: time per stage: {progress.spent(ledger)}\n{apply_write.closing(applied, left)}\n")
    return failed
