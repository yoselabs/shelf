from __future__ import annotations

import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import allow_cleanup, apply, audit_clone, init, mise_trust, reconcile, waiver_cleanup
from blueprint.audit_memory import Answers
from blueprint.model import Context
from blueprint.model_walk import walk_cache
from blueprint.profile import detect, load_state

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from blueprint.tally import Row, Run


@dataclass(frozen=True)
class Planned:
    run: Run
    fixable: tuple[Row, ...]


def _as_it_is(found: Run) -> Planned:
    return Planned(found, tuple(found.rows))


@walk_cache()
def _has_writes(repo: Path, env: Mapping[str, str], drift: Sequence[str]) -> bool:
    profile = detect(repo, load_state(repo))
    return bool(reconcile.candidates(repo)) or bool(
        profile.stacks and init.plan_steps(repo, profile.stacks, env, hooks=True, beads=True, drift=drift)
    )


def judge(
    repo: Path,
    env: Mapping[str, str],
    taken: frozenset[str],
    drift: Sequence[str],
    judge_at: Callable[[Path, Mapping[str, str], Answers | None], Run],
) -> Planned:
    if not _has_writes(repo, env, drift) and not load_state(repo).waivers and not allow_cleanup.plan(repo):
        return _as_it_is(judge_at(repo, env, None))
    context = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    with tempfile.TemporaryDirectory(prefix="blueprint-plan-") as tmp:
        copy = Path(tmp) / repo.name
        copy.mkdir()
        if not audit_clone.snapshot(context, copy):
            return _as_it_is(judge_at(repo, env, None))
        in_copy = mise_trust.for_copy(env, repo, copy)
        reconcile.remove(copy, list(reconcile.candidates(repo)))
        written = init.render_plan(copy, in_copy, taken) if context.profile.stacks else []
        if isinstance(written, int):
            return _as_it_is(judge_at(repo, env, None))
        memory = Answers()
        found = judge_at(copy, in_copy, memory)
        fixable = tuple(found.rows)
        if fixed := apply.write_files(copy, in_copy, found.rows):
            memory.rewind(fixed)
            found = judge_at(copy, in_copy, memory)
        deletions = waiver_cleanup.plan(copy, found.rows)
        allows = allow_cleanup.plan(copy)
        if allows:
            written = allow_cleanup.write(copy, allows)
            memory.rewind(written)
            found = judge_at(copy, in_copy, memory)
        if deletions:
            written = waiver_cleanup.write(copy, deletions)
            memory.rewind(written)
            found = judge_at(copy, in_copy, memory)
        return Planned(replace(found, waiver_deletions=deletions, allow_deletions=allows), fixable)
