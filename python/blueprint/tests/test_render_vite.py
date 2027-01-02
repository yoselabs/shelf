from __future__ import annotations

import re
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.profile import load_state
from blueprint.runner import run
from blueprint.stacks.node.testing import node_workspace

from blueprint import init, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

MODULE = ".config/blueprint/modules/ui.just"
NODE = ".config/blueprint/node.just"
INPUTS = ".config/blueprint/step-inputs.toml"
PACKAGE = '{"name":"ui","engines":{"node":">=24"},"devDependencies":{"vitest":"1","vite":"8"}}'


def _vite(repo: Repo, folder: str = "ui", build: str | None = "src/app/static") -> None:
    prefix = "" if folder == "." else f"{folder}/"
    repo.write(f"{prefix}package.json", PACKAGE)
    repo.write(f"{prefix}pnpm-lock.yaml", "")
    repo.write(f"{prefix}vite.config.ts", 'export default { build: { outDir: "../src/app/static", emptyOutDir: true } };\n')
    repo.write(".config/blueprint.toml", f'[[module]]\npath = "{folder}"\nstack = "node"\n' + (f'build = "{build}"\n' if build else ""))
    repo.commit()


def _steps(repo: Repo) -> list[str]:
    base = render.parts(repo.root)[".config/blueprint/base.just"]
    line = next(line for line in base.splitlines() if line.startswith("check:"))
    return re.findall(r'"([\w:-]+)"', line.split("(steps ", 1)[1].split(")", 1)[0])


def test_a_declared_build_folder_renders_the_build_and_the_committed_build_check(repo: Repo) -> None:
    _vite(repo)
    parts = render.parts(repo.root)
    module = parts[MODULE]
    assert "\nbuild: install\n    pnpm exec vite build\n" in module
    check = module.split("\nbuild-check: install\n")[1].split("\n\n")[0]
    assert 'pnpm exec vite build --outDir "$built" --emptyOutDir --logLevel error' in check
    assert "diff -r \"$built\" '../src/app/static'" in check
    assert "trap 'rm -rf \"$built\"' EXIT" in check
    assert "just ui::build" in check
    assert "ui::build-check" in _steps(repo)
    assert "ui::build" not in _steps(repo)
    assert '"ui::build-check" = ["ui/*", "src/app/static/*"' in parts[INPUTS]
    assert '"ui::build" =' not in parts[INPUTS]


def test_a_vite_folder_with_no_declared_build_folder_gates_on_a_temporary_build(repo: Repo) -> None:
    _vite(repo, build=None)
    module = render.parts(repo.root)[MODULE]
    assert 'vite build --outDir "$built"' in module
    assert "diff -r" not in module
    assert "\nbuild: install\n    pnpm exec vite build\n" in module
    assert "ui::build-check" in _steps(repo)
    assert "ui::build" not in _steps(repo)


@pytest.mark.parametrize("claim", ["module", "generated", "none"])
def test_workspace_gate_build_preserves_the_output_while_tests_read_it(repo: Repo, claim: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    output = "backend/static/app"
    repo.write(f"{output}/index.html", "committed\n")
    repo.write("frontend/vite.config.ts", f'export default {{build:{{outDir:"../{output}",emptyOutDir:true}}}};\n')
    if claim == "module":
        repo.write(".config/blueprint.toml", f'[[module]]\npath="frontend"\nstack="node"\nbuild="{output}"\n')
    elif claim == "generated":
        repo.write(".config/blueprint.toml", f'[[gate.generated]]\nname="app"\nproject="frontend"\noutputs=["{output}"]\n')
    render.write(repo.root)
    assert "frontend::build" not in _steps(repo)
    assert "frontend::build-check" in _steps(repo)
    repo.write_executable(
        "../bin/pnpm",
        '#!/bin/sh\nset -eu\nif [ "$1" = install ]; then exit 0; fi\n'
        'out="../backend/static/app"\nwhile [ "$#" -gt 0 ]; do\n'
        'if [ "$1" = --outDir ]; then shift; out="$1"; fi\nshift\ndone\n'
        f'test "$(cat "{repo.root}/{output}/index.html")" = committed\n'
        'rm -rf "$out"\nmkdir -p "$out"\nprintf "committed\\n" > "$out/index.html"\n'
        f'test "$(cat "{repo.root}/{output}/index.html")" = committed\n',
    )
    done = subprocess.run(["just", "frontend::build-check"], cwd=repo.root, env=repo.env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert (repo.root / output / "index.html").read_text() == "committed\n"


def test_a_node_folder_without_vite_renders_no_build_recipe(repo: Repo) -> None:
    _vite(repo)
    (repo.root / "ui/vite.config.ts").unlink()
    assert "build" not in render.parts(repo.root)[MODULE].replace("build-", "")


def test_the_rendered_module_is_valid_just(repo: Repo) -> None:
    _vite(repo)
    render.write(repo.root)
    dry = subprocess.run(["just", "--dry-run", "ui::build-check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert dry.returncode == 0, dry.stderr
    assert render.check(repo.root) == 0
    rows = _framework(repo)
    assert rows["framework.vite.build"][0] is Verdict.PASSING
    assert rows["framework.vite.surface-integrity"][0] is Verdict.PASSING


def test_a_flat_vite_folder_renders_flat_names_and_a_root_relative_diff(repo: Repo) -> None:
    _vite(repo, folder=".", build="dist-committed")
    flat = render.parts(repo.root)[NODE]
    assert "\nui-build: ui-install\n    pnpm exec vite build\n" in flat
    check = flat.split("\nui-build-check: ui-install\n")[1].split("\n\n")[0]
    assert "diff -r \"$built\" 'dist-committed'" in check
    assert "just ui-build" in check
    assert "ui-build-check" in _steps(repo)


def _framework(repo: Repo) -> dict[str, tuple[Verdict, str]]:
    rows = run(repo.root, concern="framework", env=repo.env).rows
    return {r.id: (r.verdict, r.evidence) for r in rows if r.id.startswith("framework.vite.")}


def test_the_vite_rows_pass_on_the_flat_render_too(repo: Repo) -> None:
    _vite(repo, folder=".", build="dist-committed")
    repo.write("vite.config.ts", 'export default { build: { outDir: "dist-committed" } };\n')
    render.write(repo.root)
    rows = _framework(repo)
    assert rows["framework.vite.build"][0] is Verdict.PASSING
    assert rows["framework.vite.surface-integrity"][0] is Verdict.PASSING


def test_the_declaration_rejects_a_build_folder_that_is_not_inside_the_repo(repo: Repo) -> None:
    for bad in ("../outside", "/abs/path", "."):
        _vite(repo, build=bad)
        assert any("build" in p for p in load_state(repo.root).problems), bad


def test_a_build_folder_on_a_python_module_is_refused(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[module]]\npath = "backend"\nstack = "python"\nbuild = "dist"\n')
    repo.commit()
    assert any("build" in p for p in load_state(repo.root).problems)


def test_init_appends_to_an_existing_npmrc_and_never_overwrites_it(repo: Repo) -> None:
    _vite(repo)
    repo.write("ui/.npmrc", "registry=https://example.test/\n")
    init.write_npmrc(repo.root)
    assert (repo.root / "ui/.npmrc").read_text() == "registry=https://example.test/\nengine-strict=true\n"
    init.write_npmrc(repo.root)
    assert (repo.root / "ui/.npmrc").read_text().count("engine-strict=true") == 1


def test_init_leaves_a_folder_with_engine_strict_off_for_the_audit_to_name(repo: Repo) -> None:
    _vite(repo)
    repo.write("ui/.npmrc", "engine-strict=false\n")
    assert init.npmrc_missing(repo.root) == ["ui/.npmrc"]
    init.write_npmrc(repo.root)
    assert "engine-strict=true" in (repo.root / "ui/.npmrc").read_text()


def test_init_writes_no_npmrc_for_a_node_folder_without_vite(repo: Repo) -> None:
    _vite(repo)
    (repo.root / "ui/vite.config.ts").unlink()
    assert init.npmrc_missing(repo.root) == []


def test_the_hygiene_row_passes_once_init_wrote_the_file(repo: Repo) -> None:
    _vite(repo)
    assert _framework(repo)["framework.vite.project-hygiene"][0] in {Verdict.FAILING, Verdict.NOT_SET_UP}
    assert init.npmrc_missing(repo.root) == ["ui/.npmrc"]
    init.write_npmrc(repo.root)
    assert (repo.root / "ui/.npmrc").read_text() == "engine-strict=true\n"
    assert init.npmrc_missing(repo.root) == []
    assert _framework(repo)["framework.vite.project-hygiene"][0] is Verdict.PASSING
