from __future__ import annotations

import configparser
import hashlib
import re
from dataclasses import dataclass, replace
from datetime import date
from typing import TYPE_CHECKING

from blueprint import agents_block, agents_docs, audit_clone, concerns, config, exception_records, image_exceptions, waivers
from blueprint.concerns.gate import gate_git
from blueprint.exemption import DETECTION
from blueprint.model import REGISTRY, Check, Context, Finding, FixedBy, Profile, Sub, Verdict, not_checked, walk_cache
from blueprint.model_registry import SEALED
from blueprint.plugins import load_plugins, notices_for, plugin_of, resolve
from blueprint.profile import State, detect, detection_notices, load_state
from blueprint.projects import discover
from blueprint.tally import Row, Run
from blueprint.tools import importlinter

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.audit_memory import Answers
    from blueprint.model_types import Override

    _Env = dict[str, str] | None
    _Ids = frozenset[str]

concerns.load()


EXPIRY_NOTICE_DAYS = 14


def expiry_notices(overrides: tuple[Override, ...], today: date, days: int = EXPIRY_NOTICE_DAYS) -> tuple[str, ...]:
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
    try:
        return config.problems(repo, agent_slots=agents_docs.slots(repo))
    except ModuleNotFoundError as exc:
        return [str(exc)]


def known_ids() -> set[str]:
    from blueprint.checkpoints import listing  # noqa: PLC0415

    return {c.id for c in listing()}


_GLOB = re.compile(r"[*?\[]")


def scoped_dead_notices(ctx: Context, row_ids: set[str]) -> tuple[str, ...]:
    out = []
    for o in ctx.overrides:
        if not o.scope or o.problem(ctx.today or date.today()) is not None:  # noqa: DTZ011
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
    return tuple(
        f"override `{o.id}` names no checkpoint this repo runs: renamed, removed or not applicable; delete it"
        for o in {o.id: o for o in overrides}.values()
        if o.id != DETECTION
        and o.id not in row_ids
        and o.id not in skipped_ids
        and not (o.scope and o.id in image_exceptions.rule_ids(row_ids))
    )


def _entries(state: State) -> list[tuple[str, str, str]]:
    return [("waiver", w.id, w.project) for w in state.waivers if w.project] + [
        ("override", o.id, o.project) for o in state.overrides if o.project
    ]


def project_problems(state: State, rows: tuple[Row, ...], folders: tuple[str, ...]) -> tuple[str, ...]:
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
    out = []
    for kind, eid, project in _entries(state):
        own = [r for r in rows if r.id == eid and r.project]
        if project in folders and own and not any(r.project == project for r in own):
            where = ", ".join(sorted({r.project for r in own}))
            out.append(
                f"{kind} {eid!r} project {project!r} excuses nothing: that checkpoint is judged for {where}; name it, or drop `project`"
            )
    return tuple(out)


def layer_notices(ctx: Context, folders: tuple[str, ...]) -> tuple[str, ...]:
    notices: list[str] = []
    for folder in folders:
        prefix = "" if folder == "." else f"{folder}/"
        try:
            config = importlinter.read_config(ctx.read, ctx.toml, prefix)
        except (configparser.Error, ValueError) as error:
            notices.append(f"{prefix}layer information unavailable: {' '.join(str(error).split())}")
        else:
            if config is not None:
                notices.extend(config.layer_notices(ctx.path(folder)))
    return tuple(notices)


def active(profile: Profile, concern: str | None = None, not_asked: dict[str, str] | None = None) -> list[Check]:
    return [
        c
        for c in REGISTRY
        if c.applies(profile) and (concern is None or c.concern == concern) and (c.id in SEALED or plugin_of(c.id) not in (not_asked or {}))
    ]


def set_hash(checks: list[Check]) -> str:
    return hashlib.sha256("\n".join(sorted(f"{c.id}@{c.version}" for c in checks)).encode()).hexdigest()[:12]


def _refused(finding: Finding) -> Finding:
    if not finding.evidence.strip():
        return not_checked("the check returned no evidence, so its verdict is refused")
    return finding


def _judge(chk: Check, ctx: Context) -> list[Sub]:
    try:
        result = chk.run(ctx)
    except Exception as exc:  # noqa: BLE001
        return [Sub(chk.concern, chk.id, chk.statement, not_checked(f"the check itself crashed: {type(exc).__name__}: {exc}"))]
    if isinstance(result, Finding):
        return [Sub(chk.concern, chk.id, chk.statement, _refused(result))]
    return [replace(s, finding=_refused(s.finding)) for s in result]


def judge_row(check_id: str, ctx: Context) -> Sub:
    (sub,) = (s for s in _judge(next(c for c in REGISTRY if c.id == check_id), ctx) if s.id == check_id)
    return sub


def _project_of(sub: Sub, roots: dict[str, str]) -> str:
    if sub.project:
        return sub.project
    return roots.get(sub.concern.removeprefix("stack/"), "") if sub.concern.startswith("stack/") else ""


def _for(entry_project: str, row_project: str) -> bool:
    return not entry_project or entry_project == row_project


@dataclass(frozen=True)
class _AcceptedPartOverrides:
    keys: frozenset[tuple[str, str]]


def _part_override_confirmed(ctx: Context, override: Override, today: date) -> bool:
    key = "accepted-part-overrides"
    if key not in ctx.memo:
        ctx.memo[key] = _AcceptedPartOverrides(exception_records.accepted_overrides(ctx.repo, today))
    accepted = ctx.memo[key]
    return isinstance(accepted, _AcceptedPartOverrides) and (override.id, override.project) in accepted.keys


def _row(chk: Check, sub: Sub, state: State, today: date, dead: list[str], *, ctx: Context) -> Row:
    finding = sub.finding
    project = _project_of(sub, dict(ctx.profile.stack_roots))
    verdict, evidence = finding.verdict, finding.evidence
    reachable = () if chk.id in SEALED else state.overrides
    override = next(
        (o for o in reachable if o.id == sub.id and not o.scope and (o.project == project if sub.project else _for(o.project, project))),
        None,
    )
    if override is not None and sub.project and not _part_override_confirmed(ctx, override, today):
        override = replace(override, unjustified="override needs the owner's confirmation of its current project and job claim")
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
            for w in (() if chk.id in SEALED or sub.project else state.waivers)
            if w.id == sub.id and w.problem is None and w.until is not None and _for(w.project, project)
        ),
        None,
    )
    if waiver is not None and verdict is Verdict.PASSING and not excused:
        dead.append(f"waiver `{waiver.id}` is unused: its checkpoint passes without it; delete it")
    elif waiver is not None and verdict is Verdict.NOT_CHECKED:
        evidence = f"waiver ignored: a waiver cannot excuse a check that could not judge ({evidence})"
    elif waiver is not None and verdict.is_bad:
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
    if row.id not in gate_git.BRANCH_AWARE or not row.verdict.is_bad:
        return row
    evidence, remediation = gate_git.branch_note(row.evidence, row.remediation, branches)
    return replace(row, evidence=evidence, remediation=remediation, fixed_by=FixedBy.OWNER)


def scoped(result: Run, project: str) -> Run:
    if project in {"", "."}:
        return result
    return replace(result, rows=tuple(r for r in result.rows if r.project == project))


def run(
    repo: Path, *, concern: str | None = None, today: date | None = None, env: dict[str, str] | None = None, memory: Answers | None = None
) -> Run:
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
    with walk_cache():
        return _judged(repo, concern=concern, audit=audit, today=today, env=env, memory=memory, skip=skip)


def _judged(repo: Path, *, concern: str | None, audit: bool, today: date | None, env: _Env, memory: Answers | None, skip: _Ids) -> Run:
    repo = repo.resolve()
    today = today or date.today()  # noqa: DTZ011
    state = load_state(repo, today)
    memo: dict[str, object] = {}
    profile = detect(repo, state, memo)
    ctx = Context(repo=repo, profile=profile, settings=state.settings, overrides=state.overrides, today=today, memo=memo)
    if env is not None:
        ctx.env = env
    folders = tuple(dict.fromkeys((*(p.folder for p in discover(repo, state.skip)), *(f for _, f in profile.stack_folders))))
    not_asked = resolve(state.plugins)
    checks = [c for c in active(profile, concern, not_asked) if c.id not in skip]
    dead: list[str] = []
    judge = _judge
    if memory is not None:
        memory.begin(profile)
        judge = memory.judging(_judge)
    with audit_clone.judging(ctx, checks, audit=audit, judge=judge) as judge_check:
        rows = tuple(
            _row(c, sub, state, today, dead, ctx=ctx)
            for c in checks
            if audit or not c.audit_only
            for sub in judge_check(c)
            if c.id in SEALED or plugin_of(sub.id) not in not_asked
        )
    if audit and (branches := gate_git.unmerged_gate_branches(ctx)):
        rows = tuple(_branch_aware(r, branches) for r in rows)
    folders = tuple(dict.fromkeys((*folders, *(row.project for row in rows if row.project))))
    skipped = 0 if audit else sum(c.audit_only for c in checks)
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
            *detection_notices(repo, state),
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
            *layer_notices(ctx, folders),
            *orphans,
        ),
    )
