"""`[[module]]` in .config/blueprint.toml: the repo states its code folders as just modules (shelf-zc4m.6).

Render reads the declaration over detection; `gate.module-declared` judges the declaration against the folders and their `mod.just`.
A module is named by its folder, never by its stack or framework (owner rule, 2026-12-03).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import render
from blueprint.model import Verdict
from blueprint.profile import load_state
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.module-declared"
CONFIG = ".config/blueprint.toml"
PACKAGE = '{"name":"ui","devDependencies":{"vitest":"1"}}'
FRONTEND = '[[module]]\npath = "frontend"\nstack = "node"\nframeworks = ["react"]\n'


def _row(repo: Repo) -> tuple[Verdict, str]:
    """The verdict and what a reader sees: the evidence and the fix."""
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


def _node(repo: Repo, folder: str = "frontend", *, mod: bool = True) -> None:
    repo.write(f"{folder}/package.json", PACKAGE)
    repo.write(f"{folder}/pnpm-lock.yaml", "")
    repo.write(f"{folder}/tsconfig.json", "{}")
    if mod:
        repo.write(f"{folder}/mod.just", "")


# --- parsing -----------------------------------------------------------------------------------------------------------------------


def test_a_module_table_is_read_with_its_path_stack_and_frameworks(repo: Repo) -> None:
    repo.write(CONFIG, FRONTEND)
    state = load_state(repo.root)
    assert [(m.path, m.stack, m.frameworks) for m in state.modules] == [("frontend", "node", ("react",))]
    assert not state.problems


def test_a_module_with_no_path_an_unknown_stack_or_a_twin_is_a_typed_problem(repo: Repo) -> None:
    repo.write(
        CONFIG,
        '[[module]]\nstack = "node"\n\n[[module]]\npath = "a"\nstack = "cobol"\n\n[[module]]\npath = "../x"\nstack = "node"\n\n'
        '[[module]]\npath = "b"\nstack = "node"\n\n[[module]]\npath = "b"\nstack = "python"\n',
    )
    problems = " | ".join(load_state(repo.root).problems)
    for text in ("needs a path", "stack 'cobol'", "inside the repo", "'b' is declared twice"):
        assert text in problems


# --- render ------------------------------------------------------------------------------------------------------------------------


def test_render_renders_only_the_declared_folder(repo: Repo) -> None:
    _node(repo, "alpha")
    _node(repo, "frontend")
    repo.write(CONFIG, FRONTEND)
    parts = render.parts(repo.root)
    assert ".config/blueprint/modules/frontend.just" in parts
    assert ".config/blueprint/modules/alpha.just" not in parts


def test_an_undeclared_node_folder_renders_nothing(repo: Repo) -> None:
    """No detection fallback (owner decision 2026-12-03): the declaration is the only source; the row fails the repo that has none."""
    _node(repo)
    assert not any("modules/" in name or name.endswith("node.just") for name in render.parts(repo.root))


# --- the row -----------------------------------------------------------------------------------------------------------------------


def test_a_declared_module_with_its_folder_and_mod_just_passes(repo: Repo) -> None:
    _node(repo)
    repo.write(CONFIG, FRONTEND)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING
    assert "frontend" in evidence


def test_a_repo_with_no_code_folder_below_the_root_is_not_judged(repo: Repo) -> None:
    repo.write("justfile", "check:\n    true\n")
    assert _row(repo)[0] is not Verdict.FAILING


def test_a_detected_stack_folder_with_no_module_fails_and_names_the_table_to_add(repo: Repo) -> None:
    _node(repo)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert 'path = "frontend"' in evidence
    assert 'stack = "node"' in evidence


def test_a_module_whose_folder_is_missing_fails(repo: Repo) -> None:
    repo.write(CONFIG, FRONTEND)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "frontend" in evidence
    assert "folder" in evidence


def test_a_module_with_no_mod_just_fails_and_says_render_creates_it(repo: Repo) -> None:
    _node(repo, mod=False)
    repo.write(CONFIG, FRONTEND)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "frontend/mod.just" in evidence
    assert "blueprint gate render" in evidence


def test_a_name_on_a_module_is_a_typed_problem_even_when_it_equals_the_folder(repo: Repo) -> None:
    for name in ("react", "node", "frontend"):
        repo.write(CONFIG, FRONTEND.replace('path = "frontend"', f'path = "frontend"\nname = "{name}"'))
        state = load_state(repo.root)
        assert not state.modules
        assert any("named by its folder" in p and "delete `name`" in p for p in state.problems)


def test_two_modules_with_one_folder_name_are_a_problem_not_a_silent_collision(repo: Repo) -> None:
    repo.write(CONFIG, '[[module]]\npath = "web/ui"\nstack = "node"\n\n[[module]]\npath = "admin/ui"\nstack = "node"\n')
    state = load_state(repo.root)
    assert [m.path for m in state.modules] == ["web/ui"]
    assert any("'web/ui' and 'admin/ui' are both named 'ui'" in p for p in state.problems)


def test_a_nested_module_is_named_by_its_own_folder_and_renders_its_body(repo: Repo) -> None:
    _node(repo, "apps/ui")
    repo.write(CONFIG, '[[module]]\npath = "apps/ui"\nstack = "node"\n')
    assert _row(repo)[0] is Verdict.PASSING
    assert ".config/blueprint/modules/ui.just" in render.parts(repo.root)


def test_a_module_at_the_root_needs_no_mod_just(repo: Repo) -> None:
    repo.write("package.json", PACKAGE)
    repo.write("pnpm-lock.yaml", "")
    repo.write("tsconfig.json", "{}")
    repo.write(CONFIG, '[[module]]\npath = "."\nstack = "node"\n')
    assert _row(repo)[0] is Verdict.PASSING


def test_the_row_passes_on_what_the_render_wrote(repo: Repo) -> None:
    _node(repo, mod=False)
    repo.write(CONFIG, FRONTEND)
    repo.write("justfile", "check:\n    true\n")
    render.write(repo.root)
    assert (repo.root / "frontend/mod.just").is_file()
    assert _row(repo)[0] is Verdict.PASSING


def test_two_modules_of_one_folder_name_fail_because_they_would_share_one_module(repo: Repo) -> None:
    _node(repo, "web/ui")
    _node(repo, "admin/ui")
    repo.write(CONFIG, '[[module]]\npath = "web/ui"\nstack = "node"\n\n[[module]]\npath = "admin/ui"\nstack = "node"\n')
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "web/ui" in evidence
    assert "admin/ui" in evidence
    assert "same module name" in evidence
