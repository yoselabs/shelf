from __future__ import annotations

import json
import re
import shlex
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node.testing import node_workspace
from python.blueprint.tests.apply_plan_support import fake_the_cli_tools

from blueprint import owner_card, status

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BUDGET = 1800
_OPTION = re.compile(r"^  [A-D]\. ", re.MULTILINE)
_PACKAGE = json.dumps({"name": "ui", "devDependencies": {"vitest": "1"}})


def test_hidden_file_advice_names_the_undeclared_nested_owner(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/e2e/biome.json", '{"files":{"includes":["**", "!src/value.ts"]}}')
    card = _card(_plan(repo), "stack.hidden-files")
    assert 'remove "!src/value.ts"' in card
    assert "frontend/e2e/biome.json" in card


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)


def _plan(repo: Repo) -> str:
    planned = status.judged(repo.root, repo.env, audit=True, concern=None)
    return status.text(status.build(repo.root, repo.env, planned.run, planned.fixable))


def _card(plan: str, row: str) -> str:
    lines = plan.splitlines()
    first = next(n for n, line in enumerate(lines) if line.startswith(f"    {row}: "))
    out = [lines[first][4:]]
    for line in lines[first + 1 :]:
        if not line.startswith("      "):
            break
        out.append(line[4:])
    return "\n".join(out)


def _misplaced_package(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("app/__init__.py", "")
    repo.commit()


def _hiding_helpers(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/package.json", _PACKAGE)
    repo.write("ui/biome.jsonc", '{"files": {"includes": ["src/**", "!tests/support"]}}\n')
    repo.write("ui/src/a.ts", "export {}\n")
    repo.write("ui/tests/support/f.ts", "export {}\n")
    repo.commit()


def test_service_structure_prints_the_layout_problem_and_offers_no_move(repo: Repo) -> None:
    _misplaced_package(repo)
    card = _card(_plan(repo), "layout.service-structure")
    assert card.splitlines()[0].startswith("layout.service-structure: ")
    assert "  records: " in card
    assert "app/" in card
    assert "git mv" not in card
    assert "blueprint exception add waiver layout.service-structure" in card
    assert len(_OPTION.findall(card)) in {2, 3, 4}
    assert len(card.encode()) <= _BUDGET


def test_hidden_files_prints_the_hidden_path_and_the_command(repo: Repo) -> None:
    _hiding_helpers(repo)
    card = _card(_plan(repo), "stack.hidden-files")
    assert "ui/tests/support" in card
    assert "blueprint exception add allow ui/tests/support" in card
    assert ".config/hidden-files/allow.toml" in card
    assert "!tests/support" in card
    assert "ui/biome.jsonc" in card
    assert len(_OPTION.findall(card)) in {2, 3, 4}
    assert len(card.encode()) <= _BUDGET


def test_hidden_files_names_an_allow_entry_that_ran_out_without_splitting_its_text(repo: Repo) -> None:
    _hiding_helpers(repo)
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"ui/tests/support" = { reason = "data", until = 2026-01-01 }\n')
    repo.commit()
    card = _card(_plan(repo), "stack.hidden-files")
    assert "ran out on 2026-01-01" in card
    assert "ui/tests/support" in card


def test_a_waiver_never_runs_longer_than_the_ninety_days_the_standard_allows() -> None:
    text = owner_card.waiver("some.row", date(2026, 12, 20))
    words = shlex.split(text)
    assert words[words.index("--since") + 1] == "2026-12-20"
    until = date.fromisoformat(words[words.index("--until") + 1])
    assert (until - date(2026, 12, 20)).days <= 90


def test_the_renderer_is_the_one_place_that_draws_a_card() -> None:
    card = owner_card.Card(
        "x.row",
        "one finding",
        ("a.py", "b.py"),
        (owner_card.Option("fix it", "green", "run: fix"), owner_card.Option("wait", "red", "edit: x")),
        "x.toml",
    )
    text = owner_card.render(card)
    assert text.splitlines()[0] == "x.row: one finding"
    assert "  A. fix it: green" in text
    assert "     do: run: fix" in text
    assert "  B. wait: red" in text
    assert text.splitlines()[-1] == "  records: x.toml"
