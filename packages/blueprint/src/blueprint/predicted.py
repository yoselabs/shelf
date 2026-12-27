from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import apply, audit_clone, init, mise_trust, reconcile
from blueprint.audit_memory import Answers
from blueprint.model import Context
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
    if not _has_writes(repo, env, drift):
        return _as_it_is(judge_at(repo, env, None))
    context = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    with tempfile.TemporaryDirectory(prefix="blueprint-plan-") as tmp:
        copy = Path(tmp) / repo.name
        copy.mkdir()
        if not audit_clone.snapshot(context, copy):
            return _as_it_is(judge_at(repo, env, None))
        in_copy = mise_trust.for_copy(env, repo, copy)
        reconcile.remove(copy, list(reconcile.candidates(repo)))
        written = init.write_plan(copy, in_copy, taken, None)
        if isinstance(written, int):
            return _as_it_is(judge_at(repo, env, None))
        memory = Answers()
        found = judge_at(copy, in_copy, memory)
        if not (fixed := apply.write_files(copy, in_copy, found.rows)):
            return Planned(found, tuple(found.rows))
        memory.rewind(fixed)
        return Planned(judge_at(copy, in_copy, memory), tuple(found.rows))
