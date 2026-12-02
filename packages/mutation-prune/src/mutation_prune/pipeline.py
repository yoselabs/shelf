"""The prune pipeline: contexts, filter, generate, clean, stages A and B, decide, verify.

1. contexts  the whole suite once with per-test coverage contexts (cached).
2. filter    candidates: owned unit tests whose covered lines are all covered by scenarios or other
             unit tests. Kept set: every other test reaching the domain's modules.
3. generate  mutants on the domain's modules, only on lines the candidates cover.
4. clean     the selected tests run twice on the mutants tree with no mutant live; failures are left out.
5. stage A   each mutant against the candidates covering its lines, with -x: K = mutants they kill.
6. stage B   each mutant in K against the kept tests covering its lines, with -x. L = what survives;
             L alone re-runs its candidates without -x, to name every candidate that kills it.
7. decide    a greedy set of candidates that kills every mutant in L is kept; the rest can go.
8. verify    each mutant in L against the kept tests plus the keepers: it must be killed.

Only pytest's exit code 1 is a kill in stage B (a hang also counts as detected there). In stage A a
hang or a run pytest cannot complete counts as a kill credited to every candidate that ran: the safe
direction both times. Nothing here edits the tests; deleting is a separate, reviewed step.
"""

from __future__ import annotations

import collections
import fnmatch
import json
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from mutation_prune.config import PruneConfig, Workspace
from mutation_prune.contexts import contexts
from mutation_prune.mutants import MutantInfo, generate, mutants_and_lines
from mutation_prune.report import ReportInput, render
from mutation_prune.runs import MutantResult, junit_ids, log, run_logged, run_mutant, run_stage, tests_hash
from mutation_prune.selection import Lines, Selection, by_function, covering, credited, func_of, greedy_cover, select

_REVEAL = ("killed", "timeout")


def clean_failures(cfg: PruneConfig, ws: Workspace, tests: list[str], logdir: Path) -> set[str]:
    """Tests that fail on the mutants tree with no mutant live (twice, to catch flaky ones)."""
    bad: set[str] = set()
    env = {**cfg.env, "PYTHONPATH": str(ws.mutants / cfg.source_parent), "MUTANT_UNDER_TEST": "", "PYTHONDONTWRITEBYTECODE": "1"}
    marks = cfg.domains.marks_expr()
    for i in (1, 2):
        junit = ws.dom / "a" / f"clean{i}.xml"
        cmd = [sys.executable, "-m", "pytest", "-q", "-n", str(cfg.workers), "--dist", "loadgroup"]
        cmd += ["-p", "no:cov", "-p", "no:cacheprovider", "-p", "no:randomly"]
        if marks:
            cmd += ["-m", marks]
        cmd += [f"--junitxml={junit}", *tests]
        rc = run_logged(cmd, ws.mutants, env, logdir / f"clean{i}.log", cfg.suite_timeout)
        if rc not in (0, 1):
            msg = f"clean run {i} failed to run (exit {rc}); see {logdir / f'clean{i}.log'}"
            raise RuntimeError(msg)
        for t, tc in junit_ids(junit, ws.mutants):
            if any(ch.tag in ("failure", "error") for ch in tc):
                bad.add(t)
        for d in sorted(Path(tempfile.gettempdir()).glob("pytest-of-*")):
            shutil.rmtree(d, ignore_errors=True)
    return bad


@dataclass
class Run:
    """One domain's run: the inputs every stage reads, and the stages' cached runner."""

    cfg: PruneConfig
    ws: Workspace
    domain: str
    full: bool
    out: Path
    by: dict[str, Lines]
    passed: dict[str, float]
    sel: Selection
    timings: dict[str, float] = field(default_factory=dict)
    infos: dict[str, MutantInfo] = field(default_factory=dict)
    bad: set[str] = field(default_factory=set)
    file_hash: dict[str, str] = field(default_factory=dict)

    @property
    def cands(self) -> list[str]:
        return [c for c in self.sel.candidates if c not in self.bad]

    @property
    def kept_ok(self) -> list[str]:
        return [k for k in self.sel.kept if k not in self.bad]

    def stage(self, tag: str, jobs: dict[str, list[str]], *, stop_first: bool) -> dict[str, MutantResult]:
        cfg, ws = self.cfg, self.ws
        marks = cfg.domains.marks_expr()
        mutants_src = ws.mutants / cfg.source_parent

        def runner(mutant: str, tests: list[str], timeout: float, stop: bool) -> tuple[str, list[str]]:  # noqa: FBT001 — run_stage's callback shape
            return run_mutant(
                ws.mutants, mutants_src, mutant, tests, marks=marks, timeout=timeout, stop_first=stop, env=cfg.env, tmp_root=cfg.tmp()
            )

        return run_stage(
            tag,
            jobs,
            diffs={m: i.diff for m, i in self.infos.items()},
            durations=self.passed,
            cache_file=ws.stage_dir(tag) / f"cache_{tag}.json",
            file_hash=self.file_hash,
            workers=cfg.workers,
            stop_first=stop_first,
            runner=runner,
        )

    def tests_for(self, pool: list[str], mutant: str) -> list[str]:
        info = self.infos[mutant]
        return covering(pool, self.by, info.file, info.lines)


@dataclass
class StageA:
    jobs: dict[str, list[str]]
    results: dict[str, MutantResult]
    credit: dict[str, set[str]]
    k: list[str]


@dataclass
class StageB:
    results: dict[str, MutantResult]
    killed_by_kept_a: set[str]
    lost: list[str]

    def kept_kills(self, m: str) -> bool:
        return m in self.killed_by_kept_a or (m in self.results and self.results[m].status in _REVEAL)


@dataclass
class Decision:
    keep: dict[str, list[str]]
    keep_funcs: set[str]
    delete_funcs: list[str]
    v_lost: list[str]


def _timed(run: Run, name: str, since: float) -> None:
    run.timings[name] = time.monotonic() - since


def prepare(cfg: PruneConfig, domain: str, *, full: bool) -> Run:
    """Contexts and the filter: who is a candidate."""
    ws = Workspace(cfg.state_dir, domain)
    out = cfg.out_root() / (domain + ("-full" if full else ""))
    out.mkdir(parents=True, exist_ok=True)
    (ws.dom / "a").mkdir(parents=True, exist_ok=True)
    (ws.dom / "b").mkdir(parents=True, exist_ok=True)
    t = time.monotonic()
    by, passed = contexts(cfg, ws)
    sel = select(cfg.domains, cfg.source, domain, by, passed)
    log(f"filter: {sel.stats}")
    (out / "candidates.txt").write_text("\n".join(sel.candidates) + "\n", encoding="utf-8")
    (out / "kept.txt").write_text("\n".join(sel.kept) + "\n", encoding="utf-8")
    run = Run(cfg, ws, domain, full, out, by, passed, sel)
    _timed(run, "contexts", t)
    return run


def build_mutants(run: Run) -> None:
    """Generate mutants on the lines the candidates cover (every covered line in full mode), then the clean run."""
    cfg, ws, domain, sel, out = run.cfg, run.ws, run.domain, run.sel, run.out
    t = time.monotonic()
    globs = cfg.domains.modules(cfg.source, domain)
    covered: dict[str, set[int]] = collections.defaultdict(set)
    for c in run.by if run.full else sel.candidates:
        if run.full and c not in run.passed:
            continue
        for f, ln in run.by[c]:
            if any(fnmatch.fnmatch(f, g) for g in globs):
                covered[f].add(ln)
    generate(cfg, ws, domain, {f: sorted(v) for f, v in covered.items()}, out)
    run.infos = mutants_and_lines(ws)
    _timed(run, "generate", t)
    log(f"generate: {len(run.infos)} mutants")
    t = time.monotonic()
    run.bad = clean_failures(cfg, ws, sorted(set(sel.candidates + sel.kept + sel.owned)), out)
    _timed(run, "clean", t)
    log(f"clean: {len(run.bad)} tests fail with no mutant live, left out: {sorted(run.bad)[:10]}")
    run.file_hash = tests_hash(cfg.root, cfg.tests_dir)


def stage_a(run: Run) -> StageA:
    """Candidate mode: the candidates covering each mutant, with -x; a mutant no candidate kills costs one
    candidate run and never reaches the kept set. Full mode: every owned unit test covering the mutant,
    without -x (a census), so each owned test's kills are known."""
    t = time.monotonic()
    first = sorted(set(run.sel.owned) - run.bad) if run.full else run.cands
    jobs = {m: run.tests_for(first, m) for m in run.infos}
    res = run.stage("census" if run.full else "a", jobs, stop_first=not run.full)
    _timed(run, "stage_a", t)
    credit = {m: credited(r.status, r.failed, jobs[m]) for m, r in res.items()}
    cand_set = set(run.cands)
    k = sorted(m for m, ks in credit.items() if ks & cand_set)
    log(f"stage A: {dict(collections.Counter(r.status for r in res.values()))}; K={len(k)}")
    return StageA(jobs, res, credit, k)


def stage_b(run: Run, a: StageA) -> StageB:
    """The kept tests, with -x. Candidate mode: the mutants in K. Full mode: every mutant no kept test
    already killed in the census, so the survivors are known too."""
    t = time.monotonic()
    cand_set = set(run.cands)
    # Only a real failure counts here: a census run that errored credits every test it ran, and
    # stage B does not count an error as detected either.
    killed_by_kept_a = {m for m, ks in a.credit.items() if a.results[m].status in _REVEAL and ks - cand_set}
    need_b = [m for m in run.infos if m not in killed_by_kept_a] if run.full else a.k
    res = run.stage("b", {m: run.tests_for(run.kept_ok, m) for m in need_b}, stop_first=True)
    _timed(run, "stage_b", t)
    out = StageB(res, killed_by_kept_a, [])
    out.lost = sorted(m for m in a.k if not out.kept_kills(m))
    log(f"stage B: {dict(collections.Counter(r.status for r in res.values()))}; L={len(out.lost)}")
    return out


def decide(run: Run, a: StageA, b: StageB) -> Decision:
    """Name every candidate that kills each lost mutant, keep a greedy cover, then verify it."""
    t = time.monotonic()
    cand_set = set(run.cands)
    if not run.full:
        # L again without -x, to name every candidate that kills each. Anything but a clean kill
        # naming its tests credits every candidate that ran. Full mode: the census named them.
        for m, r in run.stage("a_full", {m: a.jobs[m] for m in b.lost}, stop_first=False).items():
            a.credit[m] = credited(r.status, r.failed, a.jobs[m]) or set(a.jobs[m])
    _timed(run, "stage_a_full", t)
    killers = {m: a.credit[m] & cand_set for m in b.lost}
    keep = greedy_cover(killers)
    keep_funcs = {func_of(i) for i in keep}
    # A candidate left out by the clean run is never deleted: mutation could not test it.
    keep_funcs |= {func_of(i) for i in run.sel.candidates if i in run.bad}
    t = time.monotonic()
    keepers = sorted(i for i in run.sel.candidates if func_of(i) in keep_funcs and i not in run.bad)
    res_v = run.stage("verify", {m: run.tests_for(run.kept_ok + keepers, m) for m in b.lost}, stop_first=True)
    _timed(run, "verify", t)
    v_lost = sorted(m for m, r in res_v.items() if r.status not in _REVEAL)
    # A mutant the keepers do not kill with the kept set (flaky, or order-dependent): every candidate
    # that killed it in stage A stays.
    for m in v_lost:
        keep_funcs |= {func_of(i) for i in killers[m]}
    funcs = {func_of(i) for i in run.sel.candidates}
    return Decision(keep, keep_funcs, sorted(funcs - keep_funcs), v_lost)


def catch_nothing(run: Run, a: StageA) -> list[str]:
    """Tests stage A ran against at least one mutant, credited with no kill."""
    ran_any = {x for ts in a.jobs.values() for x in ts}
    credited_any = {x for ks in a.credit.values() for x in ks}
    if not run.full:
        # Under -x a candidate listed after a mutant's first killer never ran against it. Each one
        # credited with nothing so far runs once more, without -x, against the mutants A killed that it covers.
        suspects = ran_any - credited_any
        jobs = {m: [x for x in a.jobs[m] if x in suspects] for m, r in a.results.items() if r.status == "killed" and m not in set(a.k)}
        jobs = {m: ts for m, ts in jobs.items() if ts}
        t = time.monotonic()
        res = run.stage("catch", jobs, stop_first=False)
        _timed(run, "catch_nothing", t)
        credited_any |= {x for m, r in res.items() for x in credited(r.status, r.failed, jobs[m])}
    return sorted(ran_any - credited_any)


def _mean(results: dict[str, MutantResult]) -> float:
    ran = [r.ran for r in results.values() if r.ran]
    return round(sum(ran) / max(1, len(ran)), 1)


def write_report(run: Run, a: StageA, b: StageB, d: Decision, catches: list[str]) -> dict[str, object]:
    """Behaviour nothing checks (full mode): mutants no test kills. A mutant on lines no runnable test
    covers is "no tests" in both stages and counts as a survivor too."""
    infos = run.infos
    survivors = (
        sorted(m for m in infos if not a.credit.get(m) and not b.kept_kills(m) and (m not in b.results or b.results[m].status != "error"))
        if run.full
        else []
    )
    survivors_by_fn = by_function(survivors)
    stage_a_counts = dict(collections.Counter(r.status for r in a.results.values()))
    stage_b_counts = dict(collections.Counter(r.status for r in b.results.values()))
    timings = {name: round(v) for name, v in run.timings.items()}
    report: dict[str, object] = {
        "domain": run.domain,
        "mode": "full" if run.full else "candidates",
        "select": run.sel.stats,
        "mutants": len(infos),
        "stage_a": stage_a_counts,
        "tests_per_mutant_a": _mean(a.results),
        "K": len(a.k),
        "stage_b": stage_b_counts,
        "tests_per_mutant_b": _mean(b.results),
        "killed_by_kept": len(a.k) - len(b.lost),
        "L": len(b.lost),
        "left_out_by_clean_run": sorted(run.bad),
        "keep": d.keep,
        "keep_functions": sorted(d.keep_funcs),
        "delete_functions": d.delete_funcs,
        "verify_lost": d.v_lost,
        "stage_b_errors": {m: r.failed for m, r in b.results.items() if r.status == "error"},
        "catch_nothing": catches,
        "survivors_by_function": survivors_by_fn,
        "timings_s": timings,
    }
    out = run.out
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    detail = {
        m: {
            "file": i.file,
            "lines": i.lines,
            "diff": i.diff,
            "a": vars(a.results[m]) if m in a.results else None,
            "b": vars(b.results[m]) if m in b.results else None,
        }
        for m, i in infos.items()
    }
    (out / "mutants.json").write_text(json.dumps(detail), encoding="utf-8")
    text = render(
        ReportInput(
            domain=run.domain,
            full=run.full,
            stats=run.sel.stats,
            mutants=len(infos),
            stage_a=stage_a_counts,
            tests_per_mutant_a=_mean(a.results),
            k=len(a.k),
            stage_b=stage_b_counts,
            tests_per_mutant_b=_mean(b.results),
            lost=len(b.lost),
            keep=d.keep,
            keep_functions=len(d.keep_funcs),
            delete_functions=d.delete_funcs,
            verify_lost=len(d.v_lost),
            left_out=len(run.bad),
            catch_nothing=[(x, sum(1 for ts in a.jobs.values() if x in ts)) for x in catches],
            survivors_by_function=survivors_by_fn,
            timings=timings,
        )
    )
    (out / "report.md").write_text(text, encoding="utf-8")
    log("\n".join(text.splitlines()[:12]))
    return report


def prune(cfg: PruneConfig, domain: str, *, full: bool = False) -> dict[str, object]:
    """Run the pipeline for one domain; the report lands in `<out>/<domain>[-full]/`. Returns report.json's content."""
    cfg.domains.modules(cfg.source, domain)  # unknown domain: fail before any work
    run = prepare(cfg, domain, full=full)
    if not run.sel.candidates and not full:
        log("no candidates")
        report: dict[str, object] = {"domain": domain, "mode": "candidates", "select": run.sel.stats}
        (run.out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        return report
    build_mutants(run)
    a = stage_a(run)
    b = stage_b(run, a)
    d = decide(run, a, b)
    return write_report(run, a, b, d, catch_nothing(run, a))
