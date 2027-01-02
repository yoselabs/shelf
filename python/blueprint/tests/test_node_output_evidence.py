from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.config_at import as_table, reaches, read_jsonc, strings
from blueprint.profile import load_state
from blueprint.stacks.node import node_lint, node_output_candidates, node_output_evidence
from blueprint.stacks.node.testing import node_workspace
from stream_proc.testing import popen_from_run

from blueprint import adoption_moves, code_files, comment_sources, hidden_files, render

if TYPE_CHECKING:
    from blueprint.testing import Repo

_CONFIG = ".config/blueprint.toml"
_OUTPUT = "backend/static/app"
_BUNDLE = 'const a="' + "x" * 300 + '";export{a};\n'


def test_bundle_claim_belongs_to_the_nested_producer_without_declarations(repo: Repo) -> None:
    node_workspace(repo)
    repo.declare_module("frontend")
    repo.write("frontend/e2e/vite.config.ts", 'export default {build:{outDir:"dist"}};\n')
    repo.write("frontend/e2e/dist/index-AbCd1234.js", _BUNDLE)
    repo.write("frontend/e2e/dist/index.html", '<script type="module" src="index-AbCd1234.js"></script>\n')
    repo.commit()
    evidence = node_output_evidence.pending(repo.root)
    assert [(e.module, e.output) for e in evidence] == [("frontend/e2e", "frontend/e2e/dist")]
    assert node_output_evidence.write(repo.root) == [_CONFIG]
    assert "frontend/e2e/dist" in code_files.built(repo.root)
    assert node_output_evidence.pending(repo.root) == ()


def test_discovered_producer_does_not_duplicate_an_existing_parent_build_claim(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(_CONFIG, '[[module]]\npath="frontend"\nstack="node"\nbuild="frontend/e2e/dist"\n')
    repo.write("frontend/e2e/vite.config.ts", 'export default {build:{outDir:"dist"}};\n')
    repo.write("frontend/e2e/dist/index-AbCd1234.js", _BUNDLE)
    repo.write("frontend/e2e/dist/index.html", '<script type="module" src="index-AbCd1234.js"></script>\n')
    repo.commit()
    assert node_output_evidence.pending(repo.root) == ()
    assert node_output_evidence.write(repo.root) == []
    assert "frontend/e2e/dist" in code_files.built(repo.root)


def test_bundle_comparison_finds_packages_in_nested_workspaces(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/pnpm-workspace.yaml", "packages: [e2e]\n")
    repo.write(
        _CONFIG,
        '[[gate.step]]\nname="bundle"\ncommand="pnpm --filter frontend-e2e exec vite build '
        '--outDir ../../.cache/app --emptyOutDir && diff -rq .cache/app served"\n',
    )
    assert [(c.producer, c.output) for c in node_output_candidates.discover(repo.root)] == [("frontend/e2e", "served")]


def test_bundle_cannot_overlap_an_undeclared_nested_part(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/vite.config.ts", 'export default {build:{outDir:"e2e"}};\n')
    evidence = node_output_evidence.discover(repo.root)
    assert len(evidence) == 1
    assert evidence[0].problem == "overlaps module frontend/e2e"


def test_exclusion_adoption_keeps_undeclared_nested_configs(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/e2e/biome.json", '{"files":{"includes":["**", "!src/value.ts"]}}')
    repo.write(hidden_files.ALLOW_FILE, '[allow."frontend/e2e/src/value.ts"]\nreason="historical"\n')
    assert adoption_moves.lift_exclusions(repo.root) == ["frontend/e2e/biome.json"]
    assert read_jsonc(repo.root / "frontend/e2e/biome.json")["files"] == {"includes": ["**"]}


def _workspace(repo: Repo, output: str = "../backend/static/app") -> None:
    repo.write(_CONFIG, '[[module]]\npath = "."\nstack = "node"\n')
    repo.write("package.json", '{"name":"workspace"}')
    repo.write("pnpm-workspace.yaml", 'packages: ["frontend"]\n')
    repo.write("pnpm-lock.yaml", "")
    repo.write("frontend/package.json", '{"name":"board-ui"}')
    repo.write("frontend/src/main.ts", "export const main = 1;\n")
    repo.write("frontend/vite.config.ts", f'export default {{build: {{outDir: "{output}"}}}};\n')
    repo.write(f"{_OUTPUT}/index-AbCd1234.js", _BUNDLE)
    repo.write(f"{_OUTPUT}/index.html", '<script type="module" src="/static/app/index-AbCd1234.js"></script>\n')


@pytest.mark.parametrize("proof", ["config", "gate"])
def test_apply_records_and_protects_a_committed_workspace_bundle(repo: Repo, proof: str) -> None:
    _workspace(repo)
    if proof == "gate":
        repo.write("frontend/vite.config.ts", "export default {};\n")
        with (repo.root / _CONFIG).open("a") as target:
            target.write(
                '\n[[gate.step]]\nname = "bundle"\n'
                'command = "pnpm --filter board-ui exec vite build --outDir ../.cache/app '
                '--emptyOutDir && diff -rq .cache/app backend/static/app"\n'
            )
    repo.commit()
    before = (repo.root / _OUTPUT / "index-AbCd1234.js").read_bytes()
    assert _OUTPUT in code_files.built(repo.root)
    assert f"{_OUTPUT}/index-AbCd1234.js" not in comment_sources.code(repo.root)
    assert f"{_OUTPUT}/index-AbCd1234.js" not in node_lint.under_folder(repo.root, repo.root)
    assert any(_OUTPUT in step and proof in step for step in node_output_evidence.plan(repo.root))
    assert node_output_evidence.write(repo.root) == [_CONFIG]
    assert next(m for m in load_state(repo.root).modules if m.path == "frontend").build == _OUTPUT
    assert node_output_evidence.write(repo.root) == []
    assert (repo.root / _OUTPUT / "index-AbCd1234.js").read_bytes() == before
    rendered = render.parts(repo.root)[".config/blueprint/modules/frontend.just"]
    assert 'exec vite build --outDir "$built"' in rendered
    assert "    pnpm exec vite build\n" in rendered
    assert "diff -r \"$built\" '../backend/static/app'" in rendered
    assert "build-check" in rendered


@pytest.mark.parametrize("output", ["src", ".", "..", "../backend/static/app"])
def test_output_discovery_refuses_sources_and_mixed_output(repo: Repo, output: str) -> None:
    _workspace(repo, output)
    repo.write(f"{_OUTPUT}/handwritten.ts", "export const handwritten = true;\n")
    repo.commit()
    assert code_files.built(repo.root) == ()
    assert node_output_evidence.write(repo.root) == []
    assert any("refuse" in step for step in node_output_evidence.plan(repo.root))
    assert not load_state(repo.root).modules[0].build


def test_untracked_bundle_is_not_declared(repo: Repo) -> None:
    _workspace(repo)
    assert node_output_evidence.write(repo.root) == []
    assert code_files.built(repo.root) == ()


@pytest.mark.parametrize("source", ["manual.js", "manual.css", "widget.vue", "widget.svelte", "run", "package.json"])
def test_handwritten_files_beside_a_bundle_prevent_a_declaration(repo: Repo, source: str) -> None:
    _workspace(repo)
    repo.write(f"{_OUTPUT}/{source}", "export const handwritten = true;\n" if source != "package.json" else "{}")
    repo.commit()
    assert node_output_evidence.write(repo.root) == []
    assert code_files.built(repo.root) == ()
    owner = repo.root / _OUTPUT if source == "package.json" else repo.root
    assert f"{_OUTPUT}/index-AbCd1234.js" in node_lint.under_folder(repo.root, owner)


def test_a_symlinked_output_is_never_declared(repo: Repo) -> None:
    _workspace(repo, "../served")
    (repo.root / "served").symlink_to(_OUTPUT, target_is_directory=True)
    repo.commit()
    assert node_output_evidence.write(repo.root) == []
    assert code_files.built(repo.root) == ()
    assert any("symlink" in step for step in node_output_evidence.plan(repo.root))


@pytest.mark.parametrize(
    "config",
    [
        'const unused = {build: {outDir: "../backend/static/app"}}; export default {};',
        'export default {build: {outDir: "../backend/static/app"}, ...shared};',
        "export default {build: {outDir: output}};",
        'export default {test: {build: {outDir: "../backend/static/app"}}};',
    ],
)
def test_only_the_exported_literal_build_configuration_is_evidence(repo: Repo, config: str) -> None:
    _workspace(repo)
    repo.write("frontend/vite.config.ts", config)
    repo.commit()
    assert code_files.built(repo.root) == ()
    assert node_output_evidence.write(repo.root) == []


@pytest.mark.parametrize("output", ["frontend/src", "frontend", ".", "backend/static/app"])
def test_a_rebuild_diff_cannot_declare_sources_or_mixed_output(repo: Repo, output: str) -> None:
    _workspace(repo)
    repo.write("frontend/vite.config.ts", "export default {};\n")
    repo.write(f"{_OUTPUT}/handwritten.ts", "export const handwritten = true;\n")
    with (repo.root / _CONFIG).open("a") as target:
        target.write(
            '\n[[gate.step]]\nname = "bundle"\n'
            'command = "pnpm --filter board-ui exec vite build --outDir ../.cache/app '
            f'--emptyOutDir && diff -rq .cache/app {output}"\n'
        )
    repo.commit()
    assert code_files.built(repo.root) == ()
    assert node_output_evidence.write(repo.root) == []
    assert any("refuse" in step for step in node_output_evidence.plan(repo.root))


def test_inline_module_declarations_are_extended_without_a_second_module(repo: Repo) -> None:
    _workspace(repo)
    repo.write(_CONFIG, 'module = [{ path = "frontend", stack = "node" }]\n')
    repo.commit()
    assert node_output_evidence.write(repo.root) == [_CONFIG]
    assert len(load_state(repo.root).modules) == 1
    assert load_state(repo.root).modules[0].build == _OUTPUT


@pytest.mark.parametrize("declaration", ['module = [{ path = ".", stack = "node" }]\n', 'module = [\n{ path = ".", stack = "node" },\n]\n'])
def test_inline_roster_adds_the_discovered_bundle_owner(repo: Repo, declaration: str) -> None:
    _workspace(repo)
    repo.write(_CONFIG, declaration)
    repo.commit()
    assert node_output_evidence.write(repo.root) == [_CONFIG]
    assert len(load_state(repo.root).modules) == 2
    assert next(m for m in load_state(repo.root).modules if m.path == "frontend").build == _OUTPUT
    assert node_output_evidence.write(repo.root) == []


@pytest.mark.parametrize("negation", ["!backend/static", "!!backend/static/**", "!backend/static/app", None])
@pytest.mark.parametrize("config", ["biome.json", "biome.jsonc"])
@pytest.mark.parametrize("has_allow", [False, True])
def test_adoption_excludes_only_the_proved_bundle_in_the_persistent_biome_config(
    repo: Repo, negation: str | None, config: str, *, has_allow: bool
) -> None:
    _workspace(repo)
    repo.write("backend/static/other.js", "export const authored = 1;\n")
    settings = {"files": {"includes": ["**", negation]}} if negation else {}
    repo.write(config, ("// keep this explanation\n" if config.endswith("jsonc") else "") + json.dumps(settings))
    if has_allow:
        repo.write(hidden_files.ALLOW_FILE, '[allow."backend/static"]\nreason = "old blanket exclusion"\nexpires = 2027-12-31\n')
    repo.commit()
    node_output_evidence.write(repo.root)
    assert adoption_moves.lift_exclusions(repo.root) == [config]
    includes = strings(as_table(read_jsonc(repo.root / config).get("files")).get("includes"))
    if config.endswith("jsonc"):
        assert (repo.root / config).read_text().startswith("// keep this explanation\n")
    excluded = [entry.lstrip("!") for entry in includes if entry.startswith("!")]
    assert any(reaches(entry, f"{_OUTPUT}/index-AbCd1234.js") for entry in excluded)
    assert not any(reaches(entry, "backend/static/other.js") for entry in excluded)
    assert not hidden_files.found(repo.root)
    assert adoption_moves.drop_dead_entries(repo.root) == ([hidden_files.ALLOW_FILE] if has_allow else [])
    assert hidden_files.problems(repo.root, date(2026, 12, 31)) == []
    assert adoption_moves.lift_exclusions(repo.root) == []


@pytest.mark.parametrize("has_config", [False, True])
def test_folder_biome_excludes_bundles_even_before_the_repo_config_is_updated(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, *, has_config: bool
) -> None:
    _workspace(repo)
    if has_config:
        repo.write("biome.json", '{"files":{"includes":["**"]}}')
    repo.commit()
    seen: list[str] = []
    original = subprocess.run

    def report(argv: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        if argv[0] == "git":
            return original(argv, cwd=str(_options["cwd"]), text=True, capture_output=True, check=False, timeout=120)
        path = next(value.split("=", 1)[1] for value in argv if value.startswith("--config-path="))
        seen.extend(json.loads(Path(path).read_text(encoding="utf-8"))["files"]["includes"])
        return subprocess.CompletedProcess(argv, 0, '{"diagnostics": []}', "")

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(report))
    assert not node_lint.folder_biome(repo.root, repo.root).failed
    assert f"!!{_OUTPUT}/**" in seen


def test_member_adoption_updates_its_inherited_biome_config(repo: Repo) -> None:
    _workspace(repo)
    repo.write(_CONFIG, '[[module]]\npath = "frontend"\nstack = "node"\n')
    repo.write("biome.json", '{"files":{"includes":["**", "!backend/static"]}}')
    repo.commit()
    assert adoption_moves.lift_exclusions(repo.root) == ["biome.json"]
    includes = strings(as_table(read_jsonc(repo.root / "biome.json").get("files")).get("includes"))
    assert f"!!{_OUTPUT}/**" in includes
    assert "!backend/static" not in includes


def test_explicit_build_check_proves_a_bundle_with_a_fingerprint_file(repo: Repo) -> None:
    _workspace(repo)
    repo.write(_CONFIG, '[[module]]\npath="frontend"\nstack="node"\nbuild="backend/static/app"\n')
    repo.write(f"{_OUTPUT}/BUILD", "abcd  src/main.ts\n")
    repo.commit()
    assert _OUTPUT in code_files.built(repo.root)
    repo.write(f"{_OUTPUT}/source.py", "x = 1\n")
    assert _OUTPUT not in code_files.built(repo.root)
