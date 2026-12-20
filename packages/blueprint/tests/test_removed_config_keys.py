"""A config key the schema once had and dropped is a row that names it and what replaced it, and `apply` removes it (shelf-nbmm.206).

a2kay's `.config/blueprint.toml` carried `agents.hot_files` and `agents.core`; the bare plan reported them as unknown with no row to
fix them. A key that was never valid stays a plain problem, naming the nearest valid key.
"""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING

from blueprint import apply, config
from blueprint.model import FixedBy, Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.removed-config-keys"
_AGENTS = (
    '[agents]\ntoolchain_tool = "uv"\n'
    'hot_files = "backend/src/a2kay/app.py, backend/src/a2kay/serve.py"\n'
    "# the folder every feature leans on\n"
    'core = """backend/src/a2kay/core/\nand its tests"""\n'
    'formatter_tool = "ruff format"\n'
)


def _a2kay(repo: Repo, agents: str = _AGENTS) -> str:
    repo.write(".config/blueprint.toml", f"{agents}\n[settings]\nclean-clone-seconds = 240\n")
    repo.commit()
    return ".config/blueprint.toml"


def _row(repo: Repo):
    return next(r for r in run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def test_a_removed_key_is_a_row_naming_the_key_and_what_replaced_it_not_a_plain_problem(repo: Repo) -> None:
    _a2kay(repo)
    row = _row(repo)
    assert row.verdict is Verdict.FAILING
    assert row.fixed_by is FixedBy.AUTO
    assert "agents.hot_files" in row.evidence
    assert "agents.core" in row.evidence
    assert "AGENTS.md" in row.evidence  # what replaced it: the repo's own text outside the markers
    assert not [p for p in config.problems(repo.root, agent_slots={"toolchain_tool", "formatter_tool"}) if "hot_files" in p or "core" in p]


def test_apply_removes_only_the_removed_keys_and_the_row_then_passes(repo: Repo) -> None:
    path = _a2kay(repo)
    assert apply.apply(repo.root, _ROW, yes=True, env=repo.env).applied is True
    text = (repo.root / path).read_text(encoding="utf-8")
    assert tomllib.loads(text)["agents"] == {"toolchain_tool": "uv", "formatter_tool": "ruff format"}
    assert tomllib.loads(text)["settings"] == {"clean-clone-seconds": 240}
    assert _row(repo).verdict is not Verdict.FAILING


def test_a_key_that_was_never_valid_stays_a_plain_problem_naming_the_nearest_valid_key(repo: Repo) -> None:
    _a2kay(repo, '[agents]\ntoolchain_tol = "uv"\n')
    found = config.problems(repo.root, agent_slots={"toolchain_tool", "formatter_tool"})
    assert [p for p in found if "`agents.toolchain_tol`" in p and "nearest valid key: `agents.toolchain_tool`" in p]
    assert _row(repo).verdict is not Verdict.FAILING


def test_a_never_valid_schema_key_names_its_nearest_valid_key(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", "[settings]\nclean-clone-second = 240\n")
    found = config.problems(repo.root, agent_slots=set())
    assert [p for p in found if "`settings.clean-clone-second`" in p and "nearest valid key: `settings.clean-clone-seconds`" in p]
