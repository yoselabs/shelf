"""An owner row in the plan is a card: the finding, 2 to 4 options each with its consequence and exact edit, where the answer is recorded.

Run 6 (fda-docs-agent): the three owner rows printed one generic fix line each, so the owner had to ask an agent what was wrong.
One renderer draws every card (`blueprint.owner_card`); each row only supplies its facts.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import owner_card, status

from packages.blueprint.tests.apply_plan_support import fake_the_cli_tools

if TYPE_CHECKING:
    from blueprint.testing import Repo

_BUDGET = 1800  # bytes a card may take: the three generic lines took ~600 together, a card is read once and answered once
_OPTION = re.compile(r"^  [A-D]\. ", re.MULTILINE)
_PACKAGE = json.dumps({"name": "ui", "devDependencies": {"vitest": "1"}})


@pytest.fixture(autouse=True)
def _the_cli_runs_with_the_repos_fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_the_cli_tools(repo, monkeypatch)  # the test's own `monkeypatch`: one undo order for every patch of `run_process`


def _plan(repo: Repo) -> str:
    planned = status.judged(repo.root, repo.env, audit=True, concern=None)
    return status.text(status.build(repo.root, repo.env, planned.run, planned.fixable))


def _card(plan: str, row: str) -> str:
    """The card of `row` as the plan prints it (indented 4), dedented: its header line and the deeper lines under it."""
    lines = plan.splitlines()
    first = next(n for n, line in enumerate(lines) if line.startswith(f"    {row}: "))
    out = [lines[first][4:]]
    for line in lines[first + 1 :]:
        if not line.startswith("      "):
            break
        out.append(line[4:])
    return "\n".join(out)


def _stray_frontend(repo: Repo) -> None:
    repo.declare_module("frontend")
    repo.write("frontend/package.json", _PACKAGE)
    repo.write("frontend/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("frontend/src/main.ts", "export const x = 1\n")
    repo.write("frontend/dev/dev-server.mjs", "export {}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.commit()


def _hiding_fixtures(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/package.json", _PACKAGE)
    repo.write("ui/biome.jsonc", '{"files": {"includes": ["src/**", "!tests/fixtures"]}}\n')
    repo.write("ui/src/a.ts", "export {}\n")
    repo.write("ui/tests/fixtures/f.ts", "export {}\n")
    repo.commit()


def _vite_without_tests(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/package.json", '{"scripts": {"test": "node --test"}}')  # a hand-written runner, no vitest
    repo.write("ui/vite.config.ts", 'export default { build: { outDir: "../static" } };\n')
    repo.write("justfile", "check:\n\tpnpm test\n")
    repo.commit()


def test_service_structure_prints_the_stray_files_and_the_move_that_fixes_them(repo: Repo) -> None:
    _stray_frontend(repo)
    card = _card(_plan(repo), "layout.service-structure")
    assert "frontend/build_stamp.py" in card
    assert "frontend/dev/dev-server.mjs" in card
    assert "git mv frontend/build_stamp.py frontend/scripts/" in card  # the exact command, not "move them"
    assert "[[tool.blueprint.waivers]]" in card
    assert 'id = "layout.service-structure"' in card
    assert len(_OPTION.findall(card)) in {2, 3, 4}
    assert len(card.encode()) <= _BUDGET


def test_service_structure_offers_no_move_for_a_python_layout_or_a_size_cap(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("app/__init__.py", "")  # the package sits beside pyproject.toml, not under src/
    repo.commit()
    card = _card(_plan(repo), "layout.service-structure")
    assert "app/" in card
    assert "git mv" not in card  # a move command is for stray node files only
    assert "[[tool.blueprint.waivers]]" in card


def test_hidden_files_prints_the_hidden_path_and_the_allow_line_to_paste(repo: Repo) -> None:
    _hiding_fixtures(repo)
    card = _card(_plan(repo), "stack.hidden-files")
    assert "ui/tests/fixtures" in card
    assert '"ui/tests/fixtures" = ' in card  # the entry itself, ready to paste
    assert ".config/hidden-files/allow.toml" in card
    assert "!tests/fixtures" in card  # the other option: remove the negation, in this file
    assert "ui/biome.jsonc" in card
    assert len(_OPTION.findall(card)) in {2, 3, 4}
    assert len(card.encode()) <= _BUDGET


def test_hidden_files_names_an_allow_entry_that_ran_out_without_splitting_its_text(repo: Repo) -> None:
    _hiding_fixtures(repo)
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"ui/tests/fixtures" = { reason = "data", until = 2026-01-01 }\n')
    repo.commit()
    card = _card(_plan(repo), "stack.hidden-files")
    assert "ran out on 2026-01-01" in card
    assert "ui/tests/fixtures" in card


def test_the_vite_tests_card_names_the_missing_runner_and_both_ways_forward(repo: Repo) -> None:
    _vite_without_tests(repo)
    card = _card(_plan(repo), "framework.vite.tests")
    assert "ui" in card
    assert "pnpm --dir ui add -D vitest" in card
    assert 'id = "framework.vite.tests"' in card
    assert "until = " in card
    assert len(_OPTION.findall(card)) in {2, 3, 4}
    assert len(card.encode()) <= _BUDGET


def test_every_owner_card_has_the_same_shape(repo: Repo) -> None:
    _stray_frontend(repo)
    plan = _plan(repo)
    for row in ("layout.service-structure",):
        card = _card(plan, row)
        assert card.splitlines()[0].startswith(f"{row}: ")
        assert "  records: " in card


def test_a_waiver_never_runs_longer_than_the_ninety_days_the_standard_allows() -> None:
    text = owner_card.waiver("some.row", date(2026, 12, 20))
    assert 'since = "2026-12-20"' in text
    until = date.fromisoformat(re.search(r'until = "(\d{4}-\d{2}-\d{2})"', text).group(1))  # type: ignore[union-attr]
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
