"""The `stack.python-uv.dep-audit` row: passing with pip-audit as a dev dependency, failing without it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.python-uv.dep-audit"


def _verdict(repo: Repo, pyproject: str) -> Verdict:
    repo.write("pyproject.toml", pyproject)
    repo.write("uv.lock", "")
    repo.write("justfile", "check:\n\tuv run python -I -m blueprint.dep_audit\n")
    repo.commit()
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW).verdict


def test_pip_audit_as_a_dev_dependency_passes_the_row(repo: Repo) -> None:
    assert _verdict(repo, '[project]\nname = "x"\n\n[dependency-groups]\ndev = ["pip-audit"]\n') is Verdict.PASSING


def test_a_repo_without_pip_audit_does_not_pass_the_row(repo: Repo) -> None:
    assert _verdict(repo, '[project]\nname = "x"\n') in {Verdict.FAILING, Verdict.NOT_SET_UP}
