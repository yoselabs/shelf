from __future__ import annotations

import time
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from any_test_results import Outcome, collect

from any_proof import store
from any_proof.artifacts import LOG_BYTES, read_printed, write_text_artifact
from any_proof.model import Artifact, Evidence, Item, Point, State
from any_proof.runner import StreamRunner
from any_proof.status import item_state

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence
    from pathlib import Path

    from any_proof.repo import Repo
    from any_proof.runner import CommandRunner, RunResult

ABSENT_WORDS = "did not exist on the base commit"
ABSENT_EXIT = 3


def _validate(points: Sequence[Point]) -> None:
    seen: set[str] = set()
    for point in points:
        if point.acceptance in seen:
            msg = f"acceptance point {point.acceptance!r} appears twice"
            raise ValueError(msg)
        seen.add(point.acceptance)
        if point.kind.runs_command and not point.command:
            msg = f"acceptance point {point.acceptance!r} has no command"
            raise ValueError(msg)


def _one_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:200] if lines else ""


@dataclass(frozen=True)
class Setup:
    repo: Repo
    root: Path
    main: str = "main"
    runner: CommandRunner = field(default_factory=StreamRunner)
    env: Mapping[str, str] = field(default_factory=dict)
    now: Callable[[], datetime] = lambda: datetime.now(UTC)


@dataclass(frozen=True)
class _Run:
    setup: Setup
    tip: str
    tip_tree: str
    tip_work: Path
    base_work: Callable[[], tuple[str, Path]]
    directory: Path
    env: Mapping[str, str]


class _Phase:
    def __init__(self, result: RunResult, artifacts: list[Artifact], problems: list[str], tests: dict[str, int]) -> None:
        self.result = result
        self.artifacts = artifacts
        self.problems = problems
        self.tests = tests

    @property
    def ok(self) -> bool:
        return self.result.exit == 0 and not self.problems


def _run_phase(point: Point, run: _Run, work: Path, commit: str, phase: str) -> _Phase:
    directory = run.directory
    outdir = directory / point.acceptance / phase
    outdir.mkdir(parents=True, exist_ok=True)
    reports = outdir / "reports"
    reports.mkdir(exist_ok=True)
    child_env = {
        **run.env,
        "EVIDENCE_OUT": str(outdir),
        "EVIDENCE_PHASE": phase,
        "EVIDENCE_COMMIT": commit,
        "EVIDENCE_REPORTS": str(reports),
    }
    started = time.time()
    result = run.setup.runner.run(point.command, work, child_env, point.timeout)
    artifacts, problems = read_printed(result.stdout, outdir, directory, phase, point.acceptance)
    log = write_text_artifact(outdir / "run.log", result.stderr[-LOG_BYTES:] or "(no output)\n", directory, "log")
    artifacts.append(log)
    if result.timed_out:
        problems.append(f"timed out after {point.timeout:g}s")
    elif result.exit != 0:
        problems.append(f"exited {result.exit}")
    return _Phase(result, artifacts, problems, _count(point, work, reports, result, started))


def _count(point: Point, work: Path, reports: Path, result: RunResult, started: float) -> dict[str, int]:
    if not point.kind.reads_tests:
        return {}
    found = collect(work, reports, result.stdout + "\n" + result.stderr, started)
    outcomes = [outcome for outcome, _ in found.values()]
    return {name.value: outcomes.count(name) for name in Outcome}


def _needs_media(point: Point, artifacts: Sequence[Artifact]) -> str | None:
    prefix = point.kind.media_prefix
    if prefix is None:
        return None
    if any(a.mime.startswith(prefix) and a.role != "log" for a in artifacts):
        return None
    return f"no {prefix.rstrip('/')} was produced"


def _make_item(index: int, point: Point, run: _Run) -> Item:
    repo, tip, directory = run.setup.repo, run.tip, run.directory
    scope_tree = repo.tree(tip, point.scope) if point.scope else ""
    common = {
        "id": f"E{index}",
        "acceptance": point.acceptance,
        "kind": point.kind,
        "command": point.command,
        "commit": tip,
        "tree": run.tip_tree,
        "recipe": point.recipe_digest(),
        "scope": point.scope,
        "scope_tree": scope_tree,
    }
    if not point.kind.runs_command:
        return Item(status=State.needs_look, exit=None, summary="needs a person to look", **common)
    artifacts: list[Artifact] = []
    problems: list[str] = []
    if point.before and point.kind.media_prefix is not None:
        base_commit, work = run.base_work()
        before = _run_phase(point, run, work, base_commit, "before")
        if before.ok and not _needs_media(point, before.artifacts):
            artifacts.extend(before.artifacts)
        elif point.before_may_be_absent and before.result.exit == ABSENT_EXIT:
            artifacts.append(write_text_artifact(directory / point.acceptance / "before" / "absent.txt", ABSENT_WORDS, directory, "before"))
        else:
            problems.append("the before capture failed: " + "; ".join(before.problems or ["no media"]))
    after = _run_phase(point, run, run.tip_work, tip, "after")
    artifacts.extend(after.artifacts)
    problems.extend(after.problems)
    missing = _needs_media(point, after.artifacts)
    if missing is not None:
        problems.append(missing)
    problems.extend(_test_problems(point, after.tests))
    state = State.failed if problems else State.proven
    summary = "; ".join(problems) if problems else _summary(after)
    receipt: dict[str, object] = {"tests": after.tests} if point.kind.reads_tests else {}
    return Item(status=state, exit=after.result.exit, artifacts=tuple(artifacts), summary=summary[:300], receipt=receipt, **common)


def _test_problems(point: Point, tests: dict[str, int]) -> list[str]:
    if not point.kind.reads_tests:
        return []
    if tests.get("failed"):
        return [f"{tests['failed']} tests failed"]
    if not tests.get("passed"):
        return ["no passing test was counted"]
    return []


def _summary(phase: _Phase) -> str:
    if phase.tests:
        return f"{phase.tests.get('passed', 0)} passed, {phase.tests.get('failed', 0)} failed, {phase.tests.get('skipped', 0)} skipped"
    return _one_line(phase.result.stderr) or "ran and exited 0"


def capture(feature: str, tip: str, points: Sequence[Point], setup: Setup) -> Evidence:
    _validate(points)
    repo, root = setup.repo, setup.root
    env = dict(setup.env)
    directory = store.evidence_dir(root, feature, tip)
    directory.mkdir(parents=True, exist_ok=True)
    tip_tree = repo.tree(tip)
    base = repo.merge_base(tip, setup.main)
    kept = _carry(feature, tip, points, setup, directory)
    items: list[Item] = []
    with ExitStack() as stack:
        tip_work = stack.enter_context(repo.checkout(tip))
        lazy: list[Path] = []

        def base_work() -> tuple[str, Path]:
            if not lazy:
                lazy.append(stack.enter_context(repo.checkout(base)))
            return base, lazy[0]

        run = _Run(setup, tip, tip_tree, tip_work, base_work, directory, env)
        for index, point in enumerate(points, start=1):
            carried = kept.get(point.acceptance)
            if carried is not None:
                items.append(_carried(carried, index, tip, tip_tree))
            else:
                items.append(_make_item(index, point, run))
    evidence = Evidence(feature, tip, tip_tree, base, setup.now().isoformat(), tuple(items))
    store.save(directory, evidence)
    return evidence


def _carried(item: Item, index: int, tip: str, tip_tree: str) -> Item:
    origin = item.carried or {"commit": item.commit, "tree": item.tree}
    return replace(item, id=f"E{index}", commit=tip, tree=tip_tree, carried=origin)


def _carry(feature: str, tip: str, points: Sequence[Point], setup: Setup, directory: Path) -> dict[str, Item]:
    kept: dict[str, Item] = {}
    found = store.latest(setup.root, feature)
    if found is None:
        return kept
    by_point = {p.acceptance: p for p in points}
    for item in found.evidence.items:
        point = by_point.get(item.acceptance)
        if point is None:
            continue
        state, _ = item_state(item, point, setup.repo, tip, found.directory)
        if state.carries_forward:
            kept[item.acceptance] = item
            if found.directory != directory:
                store.copy_artifact_files(found.directory, directory, [a.path for a in item.artifacts])
    return kept
