"""shelf-nbmm.85: items 30 and 31 of the fda-docs-agent report, pinned as what blueprint does today."""

from __future__ import annotations

import tomllib
from importlib import resources
from typing import TYPE_CHECKING

from blueprint.model import Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_PYPROJECT = (
    '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\ndependencies = []\n'
    '[dependency-groups]\ndev = ["pytest-cov"]\n[tool.blueprint.test]\nfloor = 75\n'
)


def test_a_blueprint_test_floor_is_the_gates_own_flag_for_test_all(repo: Repo) -> None:
    """Item 30: the floor row accepts `[tool.blueprint.test] floor` when the gate runs `gate test-all`; no second flag is needed."""
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check: test\ntest:\n\tuv run blueprint gate test-all\n")
    rows = {r.id: r for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.python-uv.coverage"].verdict is Verdict.PASSING


def test_the_default_test_step_reads_the_whole_repo(repo: Repo) -> None:
    """Item 31: the default inputs for `test` are `*`; a `backend/*` list is the repo's own `[narrow]` entry, which needs a reason."""
    text = (resources.files("blueprint") / "step_inputs.toml").read_text(encoding="utf-8")
    assert tomllib.loads(text)["test"] == ["*"]
