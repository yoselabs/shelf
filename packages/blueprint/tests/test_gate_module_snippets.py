"""Plugin `.just` snippets composed per module folder (shelf-zc4m.7).

A plugin ships `snippets/<name>.just` and a `[[snippet]]` in its manifest; render composes the snippets of a module's stack into
`.config/blueprint/modules/<folder>.just`. `gate.module-snippets` fails a collision between two snippets, a snippet recipe the repo's
`mod.just` redefines, and a snippet for a stack the module does not have.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import render, snippets
from blueprint.__main__ import main
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

ROW = "gate.module-snippets"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
BODY = ".config/blueprint/modules/frontend.just"


def _plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *tables: tuple[str, str, str, str]) -> None:
    """A plugin folder with one plugin `tools` shipping each `(name, stack, frameworks, text)` snippet."""
    folder = tmp_path / "plugins"
    (folder / "snippets").mkdir(parents=True)
    manifest = 'id = "tools-x"\ntitle = "x"\ndefault = "on"\nrequires = []\nrows = []\n'
    for name, stack, frameworks, text in tables:
        manifest += f'\n[[snippet]]\nname = "{name}"\nstack = "{stack}"\nframeworks = [{frameworks}]\n'
        (folder / "snippets" / f"{name}.just").write_text(text)
    (folder / "x.toml").write_text(manifest)
    monkeypatch.setattr(snippets, "PLUGIN_DIR", folder)


def _module(repo: Repo, *, stack: str = "node", frameworks: str = '"react"', mod: str | None = None) -> None:
    repo.write("frontend/package.json", '{"name":"web"}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/tsconfig.json", "{}")
    if mod is not None:  # the render creates it (once) when absent; a test that sets it plays the repo editing its own file
        repo.write("frontend/mod.just", mod)
    repo.write(".config/blueprint.toml", f'[[module]]\npath = "frontend"\nstack = "{stack}"\nframeworks = [{frameworks}]\n')


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


def test_a_snippet_of_the_modules_stack_is_composed_into_its_body(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("storybook", "node", '"react"', "storybook:\n    pnpm exec storybook build\n"))
    _module(repo)
    body = render.parts(repo.root)[BODY]
    assert "# snippet `storybook` of plugin `tools-x`" in body
    assert "storybook:\n    pnpm exec storybook build" in body


def test_composition_is_deterministic_and_ordered_by_plugin_then_name(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("zeta", "node", "", "zeta:\n    true\n"), ("alpha", "node", "", "alpha:\n    true\n"))
    _module(repo)
    body = render.parts(repo.root)[BODY]
    assert body.index("alpha:") < body.index("zeta:")
    assert render.parts(repo.root) == render.parts(repo.root)


def test_a_snippet_whose_frameworks_the_module_lacks_is_not_composed(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("vue-only", "node", '"vue"', "vue:\n    true\n"))
    _module(repo)
    assert "vue:" not in render.parts(repo.root)[BODY]


def test_a_module_the_node_stack_does_not_render_still_gets_its_snippets(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _plugin(tmp_path, monkeypatch, ("lint-py", "python", "", "pylint:\n    uv run ruff check\n"))
    repo.write("api/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("api/mod.just", "")
    repo.write(".config/blueprint.toml", '[[module]]\npath = "api"\nstack = "python"\n')
    parts = render.parts(repo.root)
    assert "pylint:" in parts[".config/blueprint/modules/api.just"]
    assert "mod api '../../api/mod.just'" in parts[".config/blueprint/snippets.just"]


@pytest.mark.parametrize("command", ["render", "render-check"])
def test_module_destination_collision_names_the_actual_remedy(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    _plugin(tmp_path, monkeypatch, ("lint-py", "python", "", "pylint:\n    true\n"))
    repo.write(
        ".config/blueprint.toml",
        '[[module]]\npath = "apps/UI"\nstack = "python"\n[[module]]\npath = "libs/ui"\nstack = "python"\n',
    )
    before = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    flags = ["--check"] if command == "render-check" else []
    assert main(["gate", "render", "--repo", str(repo.root), *flags]) == 2
    message = capsys.readouterr().err
    assert "rendered destination collision:" in message
    assert message.count("rendered destination collision:") == 1
    assert ".config/blueprint/modules/UI.just" in message
    assert ".config/blueprint/modules/ui.just" in message
    assert "rename a module folder and update its [[module]] path" in message
    assert "case-variant" not in message
    assert {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before


def test_the_render_creates_the_standalone_mod_just_once(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("lint-py", "python", "", "pylint:\n    true\n"))
    repo.write("api/pyproject.toml", '[project]\nname = "a"\n')
    repo.write(".config/blueprint.toml", '[[module]]\npath = "api"\nstack = "python"\n')
    render.write(repo.root)
    assert "import '../.config/blueprint/modules/api.just'" in (repo.root / "api/mod.just").read_text()
    (repo.root / "api/mod.just").write_text("import '../.config/blueprint/modules/api.just'\nmine:\n    true\n")
    render.write(repo.root)
    assert "mine:" in (repo.root / "api/mod.just").read_text()


@needs_just
def test_a_two_stack_module_resolves_in_just(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(
        tmp_path,
        monkeypatch,
        ("web-build", "node", "", "build:\n    true\n"),
        ("py-lint", "python", "", "pylint:\n    true\n"),
    )
    _module(repo, frameworks="")
    repo.write("frontend/pyproject.toml", '[project]\nname = "a"\n')
    repo.write("justfile", "set allow-duplicate-recipes\ncheck:\n    true\n")
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "frontend::pylint"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    done = subprocess.run(["just", "--dry-run", "frontend::build"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


# --- the row -----------------------------------------------------------------------------------------------------------------------


def test_disjoint_snippets_pass(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("a", "node", "", "alpha:\n    true\n"), ("b", "node", "", "beta:\n    true\n"))
    _module(repo)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.PASSING
    assert "2 snippet(s)" in evidence


def test_a_repo_without_plugin_snippets_is_not_judged(repo: Repo) -> None:
    _module(repo)
    assert _row(repo)[0] is not Verdict.FAILING


def test_two_snippets_of_one_module_defining_the_same_recipe_fail(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("a", "node", "", "build:\n    true\n"), ("b", "node", "", "build:\n    false\n"))
    _module(repo)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "'a' and 'b' both define recipe 'build'" in evidence


def test_a_mod_just_that_redefines_a_snippet_recipe_fails(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("a", "node", "", "build:\n    true\n"))
    _module(repo, mod="build:\n    echo mine\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "frontend/mod.just redefines build" in evidence


def test_a_mod_just_with_its_own_recipe_and_a_comment_passes(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("a", "node", "", "build:\n    true\n"))
    _module(repo, mod="# build: is the plugin's\nmine:\n    true\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_a_snippet_for_a_stack_the_module_does_not_have_fails(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _plugin(tmp_path, monkeypatch, ("py", "python", '"react"', "pylint:\n    true\n"))
    _module(repo)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "stack 'python'" in evidence
    assert "never composed" in evidence


def test_failures_surface_one_at_a_time_in_a_fixed_order(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A mismatch, then a snippet collision, then a mod.just redefinition: fixing the first shows the next."""
    _plugin(
        tmp_path,
        monkeypatch,
        ("a", "node", "", "build:\n    true\n"),
        ("b", "node", "", "build:\n    false\n"),
        ("py", "python", '"react"', "pylint:\n    true\n"),
    )
    _module(repo, mod="build:\n    echo mine\n")
    assert "stack 'python'" in _row(repo)[1]
    _plugin(tmp_path / "second", monkeypatch, ("a", "node", "", "build:\n    true\n"), ("b", "node", "", "build:\n    false\n"))
    assert "'a' and 'b' both define recipe 'build'" in _row(repo)[1]
    _plugin(tmp_path / "third", monkeypatch, ("a", "node", "", "build:\n    true\n"))
    assert "frontend/mod.just redefines build" in _row(repo)[1]
