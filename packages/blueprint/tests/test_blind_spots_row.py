"""The `stack.python-uv.blind-spots` row: passing when the gate runs the blind-spot map, failing when it does not."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.python-uv.blind-spots"


def _verdict(repo: Repo, justfile: str) -> Verdict:
    repo.write("pyproject.toml", '[project]\nname = "x"\n')
    repo.write("uv.lock", "")
    repo.write("justfile", justfile)
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW).verdict


def test_a_gate_that_runs_the_blind_spot_map_passes_the_row(repo: Repo) -> None:
    assert _verdict(repo, "check:\n\tuv run python -I -m blueprint.blind_spots\n") is Verdict.PASSING


def test_a_gate_without_it_does_not_pass_the_row(repo: Repo) -> None:
    assert _verdict(repo, "check:\n\tuv run pyrefly check\n") in {Verdict.FAILING, Verdict.NOT_SET_UP}
