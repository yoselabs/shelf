"""The audit a plan reports, judged on the repo as the plan would leave it (shelf-nbmm.141).

A plan that judges the repo as it is lists rows (and hides some) the next plan, after `apply`, no longer shows: a legacy part still
on disk fails rows its render would pass. So the plan writes into a throwaway copy of the working tree, the legacy parts reconciled
and the files `apply` writes in place, and judges that copy. The live checkout is only read. A plan that cannot be written in the
copy (a blocked part, a refusal) is judged as the repo is: apply refuses it too.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from blueprint import apply, audit_clone, init, reconcile
from blueprint.audit_memory import Answers
from blueprint.model import Context
from blueprint.profile import detect, load_state

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from blueprint.runner import Row, Run


@dataclass(frozen=True)
class Planned:
    """The rows a plan reports, and the rows whose fixes `apply` still runs (judged before those fixes were written)."""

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
    judge_at: Callable[[Path, Answers | None], Run],
) -> Planned:
    """`judge_at` on a copy of `repo` with the plan's writes applied; on `repo` itself when nothing is to be written or the copy
    refuses. `drift` is what differs from the render, judged once by the caller.

    One audit when the plan writes nothing. With writes: the copy is judged, the row fixes `apply` makes last are written into it,
    and only the checks that read one of those files are judged again (shelf-nbmm.151); the rest keep their first answer.
    """
    if not _has_writes(repo, env, drift):
        return _as_it_is(judge_at(repo, None))
    context = Context(repo=repo, profile=detect(repo, load_state(repo)), env=dict(env))
    with tempfile.TemporaryDirectory(prefix="blueprint-plan-") as tmp:
        copy = Path(tmp) / repo.name
        copy.mkdir()
        if not audit_clone.snapshot(context, copy):
            return _as_it_is(judge_at(repo, None))
        reconcile.remove(copy, list(reconcile.candidates(repo)))
        written = init.write_plan(copy, env, taken, None)
        if isinstance(written, int):
            return _as_it_is(judge_at(repo, None))
        memory = Answers()
        found = judge_at(copy, memory)
        # The row fixes `apply` makes last: their files change rows the first judgment of the copy still shows failing.
        if not (fixed := apply.write_files(copy, env, found.rows)):
            return Planned(found, tuple(found.rows))
        memory.rewind(fixed)
        return Planned(judge_at(copy, memory), tuple(found.rows))
