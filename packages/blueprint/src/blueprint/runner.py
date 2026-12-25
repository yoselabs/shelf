"""Select the checks a repo's profile calls for and run them all in this one process."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING

from blueprint import agents_block, agents_docs, audit_clone, concerns, config, tally, waivers
from blueprint.concerns.gate import gate_git
from blueprint.exemption import DETECTION
from blueprint.model import REGISTRY, Check, Context, Finding, FixedBy, Profile, Sub, Verdict, not_checked, walk_cache
from blueprint.model_registry import SEALED
from blueprint.plugins import load_plugins, notices_for, plugin_of, resolve
from blueprint.profile import Override, State, detect, load_state
from blueprint.projects import discover

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.audit_memory import Answers

    _Env = dict[str, str] | None
    _Ids = frozenset[str]

concerns.load()


@dataclass(frozen=True)
class Row:
    """One checkpoint's line in a report (design D18)."""

    id: str
    concern: str
    statement: str
    verdict: Verdict
    set_up: bool | None
    working: bool | None
    evidence: str
    remediation: str
    fixed_by: FixedBy
    blueprint_gap: bool = False
    layer: str = "generic"
    version: int = 1
    # ADR 0036: the project (folder) the row judges: a stack row's toolchain folder; empty for a repo-wide row. Not part of `key`.
    project: str = ""
    # What turned a red row green: "override" or "waiver", else empty. Such a row counts as excused, not as a pass.
    excused: str = ""
    # What the check itself found, before an override or waiver turned it green (shelf-nbmm.183): apply's own verification reads this,
    # because an excuse is the plan's verdict on a row, never a verdict on the clone apply just checked. None: no excuse was applied.
    judged: tuple[Verdict, str] | None = None

    @property
    def key(self) -> str:
        """`id@version`, the line the audit record keeps."""
        return f"{self.id}@{self.version}"


@dataclass(frozen=True)
class Run:
    """A whole run: the profile it judged, the checkpoint-set hash, every row."""

    profile: Profile
    set_hash: str
    rows: tuple[Row, ...]
    problems: tuple[str, ...]
    # Audit-only checkpoints that apply but did not run (no `--audit`): a summary that hides them
    # shows fewer failures than the audit's README holds.
    skipped_audit: int = 0
    # Every [[override]] the repo records, scoped or not: each report lists them first.
    overrides: tuple[Override, ...] = ()
    # Old shapes still read, each with the text that replaces it: reported, never failing.
    notices: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        """1 when anything fails or is not set up; 2 when nothing fails but something went unchecked.

        A row the blueprint itself cannot judge yet (`blueprint_gap`) counts for neither: it is the
        shelf's gap, filed there, not the repo's.
        """
        verdicts = {r.verdict for r in self.rows if not r.blueprint_gap}
        if any(tally.fails_exit(r) for r in self.rows if not r.blueprint_gap) or self.problems:
            return 1
        return 2 if Verdict.NOT_CHECKED in verdicts else 0


# An override whose expiry is this near, or past, is named in every run's output (never silent).
EXPIRY_NOTICE_DAYS = 14


def expiry_notices(overrides: tuple[Override, ...], today: date, days: int = EXPIRY_NOTICE_DAYS) -> tuple[str, ...]:
    """One notice per override that expired or expires within `days`. Dated, not counted down, so a report holding it stays still."""
    out = []
    for o in overrides:
        if o.expires is None:
            continue
        scope = f" (scope `{o.scope}`)" if o.scope else ""
        if o.expires < today:
            out.append(f"override `{o.id}`{scope} expired {o.expires.isoformat()}: it excuses nothing now; renew it or fix the checkpoint")
        elif (o.expires - today).days <= days:
            out.append(f"override `{o.id}`{scope} expires {o.expires.isoformat()} (within {days} days): renew it or fix the checkpoint")
    return tuple(out)


def waiver_notices(ws: tuple[waivers.Waiver, ...], today: date) -> tuple[str, ...]:
    """One line per waiver that counts: what waits, until when, the days left. Never silent."""
    return tuple(
        f"waiver `{w.id}` until {w.until.isoformat()} ({w.days_left(today)} days left): {w.reason.strip()}"
        for w in ws
        if w.problem is None and w.until is not None
    )


def _agent_template_notices(repo: Path) -> tuple[str, ...]:
    notices: list[str] = []
    try:
        enabled = agents_block.on(repo)
    except ModuleNotFoundError as exc:
        notices.append(str(exc))
    except (OSError, UnicodeDecodeError) as exc:
        reason = (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else "invalid UTF-8"
        notices.append(f"cannot read AGENTS.md: {reason}")
    else:
        try:
            if enabled:
                agents_docs.require_templates(repo)
        except ModuleNotFoundError as exc:
            notices.append(str(exc))
        except (OSError, UnicodeDecodeError) as exc:
            reason = (exc.strerror or type(exc).__name__) if isinstance(exc, OSError) else "invalid UTF-8"
            notices.append(f"agent-doc templates unavailable: cannot read docs/agents: {reason}")
    return tuple(notices)


def _configuration_problems(repo: Path) -> list[str]:
    """Report template I/O failures that prevent config's agent-placeholder validation."""
    try:
        return config.problems(repo, agent_slots=agents_docs.slots(repo))
    except ModuleNotFoundError as exc:
        return [str(exc)]


def known_ids() -> set[str]:
    """Every checkpoint id the pinned engine has: registered checks and the per-profile stack and framework rows."""
    from blueprint.checkpoints import listing  # noqa: PLC0415 -- checkpoints.py imports this module's registry users

    return {c.id for c in listing()}


_GLOB = re.compile(r"[*?\[]")


def scoped_dead_notices(ctx: Context, row_ids: set[str]) -> tuple[str, ...]:
    """A scoped override that excused nothing: its check ran and no offender matched it, or its `detection` path is gone."""
    out = []
    for o in ctx.overrides:
        if not o.scope or o.problem(ctx.today or date.today()) is not None:  # noqa: DTZ011 -- a calendar date in the owner's zone
            continue
        if o.id == DETECTION:
            path = o.scope.rsplit(":", 1)[0] if re.search(r":\d+$", o.scope) else o.scope
            gone = not _GLOB.search(path) and not ctx.path(path.rstrip("/")).exists()
        else:
            gone = o.id in row_ids and (o.id, o.scope) not in ctx.used_overrides
        if gone:
            out.append(
                f"override `{o.id}` scope `{o.scope}` excuses nothing: no offender matches it; delete it from .config/blueprint.toml"
            )
    return tuple(out)


def orphan_override_notices(overrides: tuple[Override, ...], row_ids: set[str], skipped_ids: set[str]) -> tuple[str, ...]:
    """An override whose checkpoint is not among the run's rows: renamed, removed, or a stack the repo no longer has."""
    return tuple(
        f"override `{o.id}` names no checkpoint this repo runs: renamed, removed or not applicable; delete it"
        for o in {o.id: o for o in overrides}.values()
        if o.id != DETECTION and o.id not in row_ids and o.id not in skipped_ids
    )


def _entries(state: State) -> list[tuple[str, str, str]]:
    """`(kind, id, project)` of every waiver and override that names a project."""
    return [("waiver", w.id, w.project) for w in state.waivers if w.project] + [
        ("override", o.id, o.project) for o in state.overrides if o.project
    ]


def project_problems(state: State, rows: tuple[Row, ...], folders: tuple[str, ...]) -> tuple[str, ...]:
    """A `project` that is no project of the repo (valid folders listed), or one on a repo-wide row (no project owns it)."""
    out = []
    for kind, eid, project in _entries(state):
        if project not in folders:
            out.append(
                f"{kind} {eid!r} names project {project!r}, which is not a project of this repo (projects: {', '.join(folders) or 'none'})"
            )
        elif (own := [r for r in rows if r.id == eid]) and not any(r.project for r in own):
            out.append(f"{kind} {eid!r} names project {project!r}, but checkpoint {eid} is repo-wide: drop `project`")
    return tuple(out)


def project_notices(state: State, rows: tuple[Row, ...], folders: tuple[str, ...]) -> tuple[str, ...]:
    """A `project` entry whose checkpoint is judged for other projects only: it excuses nothing."""
    out = []
    for kind, eid, project in _entries(state):
        own = [r for r in rows if r.id == eid and r.project]
        if project in folders and own and not any(r.project == project for r in own):
            where = ", ".join(sorted({r.project for r in own}))
            out.append(
                f"{kind} {eid!r} project {project!r} excuses nothing: that checkpoint is judged for {where}; name it, or drop `project`"
            )
    return tuple(out)


def active(profile: Profile, concern: str | None = None, not_asked: dict[str, str] | None = None) -> list[Check]:
    """The registered checks that apply to `profile`, in registry order, minus those of a plugin the repo does not ask."""
    return [
        c
        for c in REGISTRY
        if c.applies(profile) and (concern is None or c.concern == concern) and (c.id in SEALED or plugin_of(c.id) not in (not_asked or {}))
    ]


def set_hash(checks: list[Check]) -> str:
    """Identity of the checkpoint set: sorted ids with each check's version."""
    return hashlib.sha256("\n".join(sorted(f"{c.id}@{c.version}" for c in checks)).encode()).hexdigest()[:12]


def _refused(finding: Finding) -> Finding:
    if not finding.evidence.strip():
        return not_checked("the check returned no evidence, so its verdict is refused")
    return finding


def _judge(chk: Check, ctx: Context) -> list[Sub]:
    try:
        result = chk.run(ctx)
    except Exception as exc:  # noqa: BLE001 -- one broken check must not hide the others' verdicts
        return [Sub(chk.concern, chk.id, chk.statement, not_checked(f"the check itself crashed: {type(exc).__name__}: {exc}"))]
    if isinstance(result, Finding):
        return [Sub(chk.concern, chk.id, chk.statement, _refused(result))]
    return [Sub(s.concern, s.id, s.statement, _refused(s.finding)) for s in result]


def judge_row(check_id: str, ctx: Context) -> Sub:
    """The one row `check_id` gives on `ctx`, without auditing the others: how a test asks one row (the fitness plugin still sees it)."""
    (sub,) = (s for s in _judge(next(c for c in REGISTRY if c.id == check_id), ctx) if s.id == check_id)
    return sub


def _project_of(sub: Sub, roots: dict[str, str]) -> str:
    """The project a row judges: `stack/<name>` rows belong to that stack's folder; every other row is repo-wide (\"\")."""
    return roots.get(sub.concern.removeprefix("stack/"), "") if sub.concern.startswith("stack/") else ""


def _for(entry_project: str, row_project: str) -> bool:
    """Whether a waiver or override with `project` (empty: repo-wide) applies to a row of `row_project`."""
    return not entry_project or entry_project == row_project


def _row(chk: Check, sub: Sub, state: State, today: date, dead: list[str], *, roots: dict[str, str]) -> Row:
    finding = sub.finding
    project = _project_of(sub, roots)
    verdict, evidence = finding.verdict, finding.evidence
    # A scoped override acts inside its check (Context.excused); only an unscoped one overrides the whole row.
    reachable = () if chk.id in SEALED else state.overrides
    override = next((o for o in reachable if o.id == sub.id and not o.scope and _for(o.project, project)), None)
    excused = ""
    if override is not None and verdict.is_quiet and override.problem(today) is None:
        dead.append(f"override `{override.id}` is dead: its checkpoint passes without it; delete it from .config/blueprint.toml")
    if override is not None and verdict.is_bad:
        problem = override.problem(today)
        if problem is None:
            verdict = Verdict.PASSING
            excused = "override"
            kind = f" {override.code}" if override.code else ""
            evidence = f"override{kind} {override.lasts}, decided by {override.decided_by}: {override.reason} (saw: {evidence})"
        else:
            evidence = f"{evidence}; {problem}"
    waiver = next(
        (
            w
            for w in (() if chk.id in SEALED else state.waivers)
            if w.id == sub.id and w.problem is None and w.until is not None and _for(w.project, project)
        ),
        None,
    )
    if waiver is not None and verdict.is_quiet:
        dead.append(f"waiver `{waiver.id}` is unused: its checkpoint passes without it; delete it")
    elif waiver is not None and verdict is Verdict.NOT_CHECKED:
        evidence = f"waiver ignored: a waiver cannot excuse a check that could not judge ({evidence})"
    elif waiver is not None:
        evidence = (
            f"waived until {waiver.until.isoformat()} ({waiver.days_left(today)} days left): {waiver.reason.strip()} (saw: {evidence})"  # type: ignore[union-attr]
        )
        verdict = Verdict.PASSING
        excused = "waiver"
    return Row(
        sub.id,
        sub.concern,
        sub.statement,
        verdict,
        finding.set_up,
        finding.working,
        evidence,
        finding.remediation,
        finding.fixed_by,
        finding.blueprint_gap,
        chk.layer,
        chk.version,
        project,
        excused,
        (finding.verdict, finding.evidence) if excused else None,
    )


def _branch_aware(row: Row, branches: dict[str, list[str]]) -> Row:
    """An unmerged branch holding gate files makes the gate rows' fix the owner's call (merge it, or remediate main)."""
    if row.id not in gate_git.BRANCH_AWARE or not row.verdict.is_bad:
        return row
    evidence, remediation = gate_git.branch_note(row.evidence, row.remediation, branches)
    return replace(row, evidence=evidence, remediation=remediation, fixed_by=FixedBy.OWNER)


def scoped(result: Run, project: str) -> Run:
    """`result` for one project: only its rows (the repo-wide ones belong to the repo, not to a project). "." is the whole repo."""
    if project in {"", "."}:
        return result
    return replace(result, rows=tuple(r for r in result.rows if r.project == project))


def run(
    repo: Path, *, concern: str | None = None, today: date | None = None, env: dict[str, str] | None = None, memory: Answers | None = None
) -> Run:
    """Run every applicable check on `repo` except the audit-only ones: the per-commit gate. `memory`: see `audit_memory`."""
    return _run_checks(repo, concern=concern, audit=False, today=today, env=env, memory=memory)


def run_audit(
    repo: Path,
    *,
    concern: str | None = None,
    today: date | None = None,
    env: dict[str, str] | None = None,
    memory: Answers | None = None,
    skip: frozenset[str] = frozenset(),
) -> Run:
    """Run every applicable check on `repo`, the slow and machine-state (audit-only) ones too, except the check ids in `skip`."""
    return _run_checks(repo, concern=concern, audit=True, today=today, env=env, memory=memory, skip=skip)


def _run_checks(
    repo: Path,
    *,
    concern: str | None,
    audit: bool,
    today: date | None,
    env: dict[str, str] | None,
    memory: Answers | None,
    skip: frozenset[str] = frozenset(),
) -> Run:
    with walk_cache():  # an audit reads the repo and never writes it, and asks the same tree hundreds of times
        return _judged(repo, concern=concern, audit=audit, today=today, env=env, memory=memory, skip=skip)


def _judged(repo: Path, *, concern: str | None, audit: bool, today: date | None, env: _Env, memory: Answers | None, skip: _Ids) -> Run:
    repo = repo.resolve()
    today = today or date.today()  # noqa: DTZ011 -- override expiry is a calendar date in the owner's zone
    state = load_state(repo, today)
    memo: dict[str, object] = {}  # one run asks the repo each question once, profile detection included
    profile = detect(repo, state, memo)
    ctx = Context(repo=repo, profile=profile, settings=state.settings, overrides=state.overrides, today=today, memo=memo)
    if env is not None:
        ctx.env = env
    roots = dict(profile.stack_roots)
    folders = tuple(dict.fromkeys((*(p.folder for p in discover(repo, state.skip)), *(f for _, f in profile.stack_folders))))
    not_asked = resolve(state.plugins)
    checks = [c for c in active(profile, concern, not_asked) if c.id not in skip]
    dead: list[str] = []
    judge = _judge
    if memory is not None:
        memory.begin(profile)
        judge = memory.judging(_judge)
    # A check such as stack.roles reports rows of other plugins (stack.<name>.<role>): drop the ones of a plugin not asked.
    with audit_clone.judging(ctx, checks, audit=audit, judge=judge) as judge_check:
        rows = tuple(
            _row(c, sub, state, today, dead, roots=roots)
            for c in checks
            if audit or not c.audit_only
            for sub in judge_check(c)
            if c.id in SEALED or plugin_of(sub.id) not in not_asked
        )
    if audit and (branches := gate_git.unmerged_gate_branches(ctx)):
        rows = tuple(_branch_aware(r, branches) for r in rows)
    skipped = 0 if audit else sum(c.audit_only for c in checks)
    # Only a whole run knows which ids exist: a one-concern run would call every other concern's override an orphan.
    orphans = (
        orphan_override_notices(state.overrides, {r.id for r in rows}, {c.id for c in checks if c.audit_only and not audit} | skip)
        if concern is None
        else ()
    )
    template_notices = _agent_template_notices(repo)
    configuration = [notice for notice in template_notices if notice.startswith("agent-doc templates unavailable:")] or (
        _configuration_problems(repo)
    )
    return Run(
        profile=profile,
        set_hash=set_hash(active(profile, None, not_asked)),
        rows=rows,
        problems=(
            *state.problems,
            *waivers.unknown(state.waivers, known_ids()),
            *project_problems(state, rows, folders),
            *(
                problem
                for problem in configuration
                if not problem.startswith("agent-doc templates unavailable:") and problem not in template_notices
            ),
        ),
        skipped_audit=skipped,
        overrides=state.overrides,
        notices=(
            *state.notices,
            *template_notices,
            *(
                problem
                for problem in configuration
                if problem.startswith("agent-doc templates unavailable:") and problem not in template_notices
            ),
            *notices_for(not_asked, load_plugins()),
            *ctx.notices,
            *expiry_notices(state.overrides, today),
            *dead,
            *waiver_notices(state.waivers, today),
            *(waivers.stray(repo) if concern is None else ()),
            *scoped_dead_notices(ctx, {r.id for r in rows} - {r.id for r in rows if r.verdict is Verdict.NOT_CHECKED}),
            *project_notices(state, rows, folders),
            *orphans,
        ),
    )
