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
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("uv.lock", "")
    repo.write("justfile", "check: test\ntest:\n\tuv run blueprint gate test-all\n")
    rows = {r.id: r for r in run(repo.root, concern="stack", env=repo.env).rows}
    assert rows["stack.python-uv.coverage"].verdict is Verdict.PASSING


def test_the_default_test_step_reads_the_whole_repo(repo: Repo) -> None:
    text = (resources.files("blueprint") / "step_inputs.toml").read_text(encoding="utf-8")
    assert tomllib.loads(text)["test"] == ["*"]
