from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint.stacks.node import discovery, gate_js, node_lint
from blueprint.stacks.node.checked_files import checked_files, job_files
from blueprint.stacks.node.design_rules import design_ast, node_design
from blueprint.stacks.node.design_rules.node_sources import Sources
from blueprint.stacks.node.testing import node_workspace
from blueprint.testing import run_exception_cli
from stream_proc.testing import popen_from_run

from blueprint import escape_ledger, findings, findings_baseline, floor, init

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from blueprint.testing import Repo

_RULE = "node-env-outside-settings"
_READ = "export const secret = process.env.SECRET;\n"


def test_nested_e2e_part_keeps_test_classification(repo: Repo) -> None:
    node_workspace(repo)
    path = "frontend/e2e/steps/x.ts"
    repo.write(path, _READ)
    part = discovery.part(repo.root, "frontend/e2e")
    assert node_design.scan(repo.root, [path], [path]) == {}
    assert path in job_files(part, "tests", (path,))
    assert path not in checked_files(repo.root, part, "coverage minimum")


def test_design_refusal_names_growing_rules_and_files(design_repo: Path, repo: Repo, capsys: pytest.CaptureFixture[str]) -> None:
    node_workspace(repo)
    assert node_design.adopt(design_repo) == 0
    paths = [f"backend/src/growth{number:02}.ts" for number in range(12)]
    for path in paths:
        repo.write(path, _READ)
    assert node_design.adopt(design_repo) == 1
    output = capsys.readouterr().out
    assert "only shrinks" in output
    assert _RULE in output
    assert paths[0] in output
    assert "and " in output
    assert " more" in output


@pytest.mark.parametrize("has_base", [False, True])
def test_baseline_refusal_names_growth_without_a_historical_count(
    design_repo: Path, repo: Repo, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, *, has_base: bool
) -> None:
    node_workspace(repo)
    repo.declare_module("backend")
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    (repo.bin_dir / "base-design.json").write_text("{}\n")
    diagnostics = []
    for number in range(12):
        path = f"src/growth{number:02}.ts"
        repo.write(f"backend/{path}", "export {};\n")
        diagnostics.append({"category": "lint/suspicious/noExplicitAny", "message": "any", "location": {"path": path}})
    repo.fake_tool(repo.bin_dir / "pnpm", json.dumps({"diagnostics": diagnostics}))
    assert findings_baseline.baseline(design_repo, lock_it=True) == 0
    capsys.readouterr()
    before = (design_repo / findings.RECORD).read_bytes()
    if not has_base:
        monkeypatch.setenv("DESIGN_HAS_BASE", "0")
    repo.fake_tool(repo.bin_dir / "pnpm", json.dumps({"diagnostics": diagnostics * 2}))
    assert findings_baseline.baseline(design_repo, lock_it=True) == 1
    output = capsys.readouterr().out
    assert "only shrinks" in output
    assert "biome:suspicious/noExplicitAny" in output
    assert "backend/src/growth00.ts" in output
    assert f"and {4 if has_base else 5} more" in output
    assert (design_repo / findings.RECORD).read_bytes() == before


def test_escape_lock_refusal_bounds_its_rule_and_file_list(design_repo: Path, repo: Repo) -> None:
    node_workspace(repo)
    for number in range(12):
        repo.write(f"backend/tools/check{number:02}.py", "from typing import Any\nvalue: Any\n")
    code, lines = escape_ledger.command(design_repo, date(2027, 1, 2), lock_it=True)
    assert code == 1
    refusal = lines.index(f"escapes: refused, {escape_ledger.CONSTRUCTS} only shrinks")
    details = lines[refusal + 1]
    assert "`any`" in details
    assert "backend/tools/check00.py" in details
    assert "and 16 more" in details


def test_design_ownership_retains_manifestless_parts(repo: Repo) -> None:
    node_workspace(repo)
    repo.declare_module("shipped")
    repo.write("shipped/main.js", "export {};\n")
    paths = ["frontend/e2e/src/value.ts", "shipped/main.js"]
    sources = Sources(repo.root, paths, ())
    assert {path: owner.root if owner else None for path, owner in sources.owners.items()} == {
        "frontend/e2e/src/value.ts": "frontend/e2e",
        "shipped/main.js": "shipped",
    }


@pytest.mark.parametrize("suffix", ["ts", "tsx", "mjs"])
@pytest.mark.parametrize(
    ("body", "count"),
    [
        ("const env = { ...process.env };", 0),
        ("const kept = Object.entries(process.env).filter(([n]) => KEEP.test(n));", 0),
        ("const own = { PATH: process.env.PATH, HOME: cwd };", 0),
        (
            "const kept = Object.entries(process.env).filter(([n]) => KEEP.test(n)); const own = { PATH: process.env.PATH, HOME: cwd };",
            0,
        ),
        ("const own = { OTHER: process.env.PATH };", 1),
        ("const own = { PATH: process.env.PATH || fallback };", 1),
        ("const value = process.env.PATH;", 1),
        ("const own = { ...process.env.PATH };", 1),
        ("const value = Object.keys(process.env);", 1),
        ("const own = { ...process.env }; const secret = process.env.SECRET;", 1),
    ],
)
def test_child_process_environment_forwarding(tmp_path: Path, suffix: str, body: str, count: int) -> None:
    path = f"spawn.{suffix}"
    (tmp_path / path).write_text('import { spawn } from "node:child_process";\n' + body)
    assert len(node_design.scan(tmp_path, [path], [path]).get((_RULE, path), ())) == count


@pytest.mark.parametrize("prefix", ["", '// import { spawn } from "node:child_process";\n'])
def test_forwarding_requires_a_real_child_process_import(tmp_path: Path, prefix: str) -> None:
    (tmp_path / "app.ts").write_text(prefix + "const env = { ...process.env, PATH: process.env.PATH }; Object.entries(process.env);")
    assert len(node_design.scan(tmp_path, ["app.ts"], ["app.ts"])[_RULE, "app.ts"]) == 3


@pytest.mark.parametrize("suffix", ["js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts"])
@pytest.mark.parametrize("prefix", ["", "// ast-grep-ignore\n", "// ast-grep-ignore: node-env-outside-settings\n"])
def test_source_env_reads_cannot_be_silenced(tmp_path: Path, suffix: str, prefix: str) -> None:
    path = f"app.{suffix}"
    (tmp_path / path).write_text(prefix + _READ)
    found = node_design.scan(tmp_path, [path], [path])
    assert len(found[_RULE, path]) == 1
    assert found[_RULE, path][0].startswith(f"{path}:{2 if prefix else 1}:")
    assert "settings module" in found[_RULE, path][0]
    assert "pass the value in" in found[_RULE, path][0]
    assert (tmp_path / path).read_text() == prefix + _READ


@pytest.mark.parametrize(
    "path",
    [
        "settings.ts",
        "nested/config.mjs",
        "nested/settings.cts",
        "app.test.ts",
        "app.spec.jsx",
        "tests/app.ts",
        "__tests__/app.js",
        "e2e/browser.ts",
        "vite.config.ts",
        ".dependency-cruiser.cjs",
    ],
)
def test_settings_tests_and_tool_configs_are_exempt(tmp_path: Path, path: str) -> None:
    (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / path).write_text(_READ)
    assert node_design.scan(tmp_path, [path], [path]) == {}


@pytest.mark.parametrize("output", ["declared", "vite", "generated", "minified"])
def test_generated_code_never_reaches_any_design_rule(tmp_path: Path, output: str) -> None:
    path = "server/static/app/main.js" if output != "minified" else "vendor/app.min.js"
    (tmp_path / path).parent.mkdir(parents=True)
    (tmp_path / path).write_text(_READ)
    (tmp_path / ".config").mkdir()
    if output == "declared":
        (tmp_path / ".config/blueprint.toml").write_text('[[module]]\npath = "ui"\nstack = "node"\nbuild = "server/static/app"\n')
    elif output == "vite":
        (tmp_path / "ui").mkdir()
        (tmp_path / "ui/vite.config.ts").write_text(
            'import { defineConfig } from "vite";\n'
            'export default defineConfig({ plugins: [plugin()], build: { outDir: "../server/static/app" } });'
        )
    elif output == "generated":
        (tmp_path / "pyproject.toml").write_text(
            "[tool.blueprint.gate]\n[[tool.blueprint.gate.generated]]\n"
            'name = "app"\ncommand = "build-app"\noutputs = ["server/static/app"]\n'
        )
    files = [path, "ui/vite.config.ts"] if output == "vite" else [path]
    assert node_design.scan(tmp_path, files, files) == {}


@pytest.mark.parametrize("source", ['const text = "process.env";\n', "// process.env\n", "const env = other.process.env;\n"])
def test_env_rule_matches_syntax_not_text(tmp_path: Path, source: str) -> None:
    (tmp_path / "app.ts").write_text(source)
    assert node_design.scan(tmp_path, ["app.ts"], ["app.ts"]) == {}


@pytest.fixture
def design_repo(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> Path:
    git = shutil.which("git")
    assert git is not None
    script = (
        '#!/bin/sh\ncase "$1" in\n'
        "for-each-ref) echo refs/heads/main;;\n"
        'merge-base) [ "${DESIGN_HAS_BASE:-1}" = 1 ] || exit 1; echo base;;\n'
        'show) case "$2" in *rule-floor.json) cat "${0%/*}/base-design.json" 2>/dev/null;; *) exit 1;; esac;;\n'
        "diff|log|ls-tree) exit 0;;\n"
        f'*) exec "{git}" "$@";;\nesac\n'
    )
    repo.write_executable("../bin/git", script)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    repo.write(findings.RECORD, "{}\n")
    repo.write("app.ts", _READ)
    repo.fake_tool(repo.bin_dir / "biome", '{"diagnostics": []}')
    repo.fake_tool(repo.bin_dir / "tsc", "")
    return repo.root


@pytest.mark.parametrize("base", [False, True])
def test_apply_seeds_existing_floor_once_and_only_lowers(design_repo: Path, monkeypatch: pytest.MonkeyPatch, *, base: bool) -> None:
    if not base:
        monkeypatch.setenv("DESIGN_HAS_BASE", "0")
    assert node_design.adopt(design_repo) == 0
    if base:
        assert node_design.judge(design_repo, ["app.ts"], ["app.ts"]) == 0
    record = design_repo / node_design.RECORD
    before = record.read_bytes()
    (design_repo / "app.ts").write_text(_READ + _READ)
    assert node_design.adopt(design_repo) == 1
    assert record.read_bytes() == before
    assert node_design.judge(design_repo, ["app.ts"], ["app.ts"]) == 1
    (design_repo / "app.ts").write_text("export {};\n")
    assert any("lower" in step for step in node_design.plan(design_repo))
    assert node_design.adopt(design_repo) == 0
    (design_repo / "app.ts").write_text(_READ)
    assert node_design.adopt(design_repo) == 1


@pytest.mark.parametrize("existing", ["export {};\n", _READ])
def test_later_rules_seed_even_if_they_find_nothing(design_repo: Path, existing: str) -> None:
    (design_repo / node_design.RECORD).write_text(json.dumps({f"seed:older-rule {node_design.RECORD}": 0}))
    (design_repo / "app.ts").write_text(existing)
    assert node_design.adopt(design_repo) == 0
    before = (design_repo / node_design.RECORD).read_bytes()
    (design_repo / "app.ts").write_text(existing + _READ)
    assert node_design.adopt(design_repo) == 1
    assert (design_repo / node_design.RECORD).read_bytes() == before


def test_deleted_seed_cannot_launder_growth(design_repo: Path, repo: Repo) -> None:
    assert node_design.adopt(design_repo) == 0
    record = design_repo / node_design.RECORD
    (repo.bin_dir / "base-design.json").write_bytes(record.read_bytes())
    record.unlink()
    (design_repo / "app.ts").write_text(_READ + _READ)
    assert node_design.adopt(design_repo) == 1
    assert node_design.judge(design_repo, ["app.ts"], ["app.ts"]) == 1


def test_approval_counts_and_unused_approvals_are_judged(design_repo: Path) -> None:
    (design_repo / "app.ts").write_text("export {};\n")
    assert node_design.adopt(design_repo) == 0
    (design_repo / "app.ts").write_text(_READ)
    added = run_exception_cli(design_repo, ["add", "approval", _RULE, "--file", "app.ts", "--reason", "test approval"], date(2026, 12, 30))
    assert added.returncode == 0, added.stderr
    identifier = re.search(r"\b[0-9a-f]{12}\b", added.stdout)
    assert identifier is not None, added.stdout
    confirmed = run_exception_cli(design_repo, ["yes", identifier.group(), "--said", "Approved for this test"], date(2026, 12, 30))
    assert confirmed.returncode == 0, confirmed.stderr
    assert node_design.judge(design_repo, ["app.ts"], ["app.ts"]) == 0
    (design_repo / "app.ts").write_text("export {};\n")
    assert node_design.judge(design_repo, ["app.ts"], ["app.ts"]) == 1


@pytest.mark.parametrize("surface", ["folder", "loose"])
def test_design_findings_run_in_existing_lint_steps(
    design_repo: Path, repo: Repo, surface: str, capsys: pytest.CaptureFixture[str]
) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("biome.json", '{"extends": [".config/blueprint/biome.base.json"]}')
    repo.fake_tool(repo.bin_dir / "pnpm", '{"diagnostics": []}')
    repo.fake_tool(repo.bin_dir / "biome", '{"diagnostics": []}')
    repo.fake_tool(repo.bin_dir / "tsc", "")
    code = node_lint.lint(design_repo, design_repo) if surface == "folder" else gate_js.js_lint(design_repo, whole=True)
    assert code == 1
    assert "app.ts:1: Read process.env" in capsys.readouterr().out


def test_record_has_per_rule_file_counts(design_repo: Path) -> None:
    assert node_design.adopt(design_repo) == 0
    record = json.loads((design_repo / node_design.RECORD).read_text())
    assert record[f"{_RULE} app.ts"] == 1


def test_apply_plans_missing_rule_seeds_with_an_existing_floor(design_repo: Path, repo: Repo) -> None:
    repo.declare_module(".")
    steps = init.plan_steps(design_repo, ("node",), repo.env, hooks=False, beads=False, drift=())
    assert any(node_design.RECORD in step and _RULE in step for step in steps)
    assert node_design.adopt(design_repo) == 0
    assert not node_design.plan(design_repo)


def test_design_adoption_preserves_other_tools(design_repo: Path) -> None:
    (design_repo / findings.RECORD).write_text(json.dumps({"ruff:F401 elsewhere.py": 2}))
    assert node_design.adopt(design_repo) == 0
    record = json.loads((design_repo / findings.RECORD).read_text())
    assert record["ruff:F401 elsewhere.py"] == 2
    assert record[f"{_RULE} app.ts"] == 1


def test_new_design_seeds_do_not_break_other_tools_before_commit(design_repo: Path, repo: Repo) -> None:
    (repo.bin_dir / "base-design.json").write_text("{}\n")
    assert node_design.adopt(design_repo) == 0
    assert findings.judge(design_repo, findings.Found("biome", {}), ["app.ts"]) == 0
    assert findings_baseline.baseline(design_repo, lock_it=True) == 0
    assert json.loads((design_repo / findings.RECORD).read_text())[f"{_RULE} app.ts"] == 1


@pytest.mark.parametrize("action", ["lower", "baseline"])
def test_other_tools_cannot_erase_zero_finding_seeds(design_repo: Path, action: str) -> None:
    (design_repo / "app.ts").write_text("export {};\n")
    assert node_design.adopt(design_repo) == 0
    before = (design_repo / findings.RECORD).read_bytes()
    if action == "lower":
        assert findings.lower(design_repo, findings.Found("ruff", {}), date(2026, 12, 30), [])
    else:
        assert findings_baseline.baseline(design_repo, lock_it=True) == 0
    assert (design_repo / findings.RECORD).read_bytes() == before
    (design_repo / "app.ts").write_text(_READ)
    assert node_design.adopt(design_repo) == 1


def test_judging_one_file_does_not_lower_another(design_repo: Path) -> None:
    (design_repo / "other.ts").write_text(_READ)
    assert node_design.adopt(design_repo) == 0
    before = (design_repo / findings.RECORD).read_bytes()
    assert node_design.judge(design_repo, ["app.ts"], ["app.ts", "other.ts"]) == 0
    assert (design_repo / findings.RECORD).read_bytes() == before


def test_removing_the_last_source_lowers_its_count_and_keeps_the_seed(design_repo: Path) -> None:
    assert node_design.adopt(design_repo) == 0
    (design_repo / "app.ts").unlink()
    assert node_design.scan(design_repo, ["app.ts"], ["app.ts"]) == {}
    assert any("lower" in step for step in node_design.plan(design_repo))
    assert node_design.adopt(design_repo) == 0
    (design_repo / "app.ts").write_text(_READ)
    assert node_design.adopt(design_repo) == 1


def test_all_languages_share_one_ast_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for path in ("app.ts", "component.tsx", "script.js"):
        (tmp_path / path).write_text(_READ)
    run = subprocess.run
    calls: list[list[str]] = []

    def tracked(argv: list[str], *, cwd: Path, capture_output: bool, check: bool, timeout: float) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv)
        return run(argv, cwd=cwd, capture_output=capture_output, check=check, timeout=timeout)

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(tracked))
    assert {
        hit.path
        for hit in design_ast.scan(tmp_path, ["app.ts", "component.tsx", "script.js"])
        if hit.rule.removesuffix("-tsx") == "node-env-outside-settings"
    } == {"app.ts", "component.tsx", "script.js"}
    assert len(calls) == 1
    assert calls[0][1] == "scan"


@pytest.mark.parametrize("surface", ["folder", "loose"])
def test_lint_reuses_discovery_and_refreshes_on_the_next_call(
    design_repo: Path, repo: Repo, monkeypatch: pytest.MonkeyPatch, surface: str
) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.fake_tool(repo.bin_dir / "pnpm", '{"diagnostics": []}')
    script = (repo.bin_dir / "git").read_text()
    repo.write_executable(
        "../bin/git",
        script.replace("#!/bin/sh\n", '#!/bin/sh\nif [ "$1" = ls-files ]; then echo listed >> "${0%/*}/listings"; fi\n'),
    )
    walk = os.walk
    discoveries: list[str] = []

    def count_walk(root: Path) -> Iterator[tuple[str, list[str], list[str]]]:
        if root == design_repo:
            discoveries.append(str(root))
        return walk(root)

    monkeypatch.setattr(os, "walk", count_walk)
    for iteration in range(2):
        if iteration:
            repo.write("new.ts", _READ)
        code = node_lint.lint(design_repo, design_repo) if surface == "folder" else gate_js.js_lint(design_repo, whole=True)
        assert code == 1
        assert len((repo.bin_dir / "listings").read_text().splitlines()) == iteration + 1
        assert len(discoveries) == iteration + 1


def test_coverage_findings_freeze_per_source_and_refuse_new_files(design_repo: Path, repo: Repo) -> None:
    rule = "node-coverage-all-sources"
    repo.write("app.ts", "export {};")
    repo.write("package.json", '{"scripts":{"test":"vitest run --coverage"}}')
    repo.write("vitest.config.ts", "export default { test: { coverage: {} } };")
    repo.write("src/old.ts", "export {};")
    assert node_design.adopt(design_repo) == 0
    held = (design_repo / node_design.RECORD).read_bytes()
    assert json.loads(held)[f"{rule} src/old.ts"] == 1
    repo.write("src/new.ts", "export {};")
    assert node_design.adopt(design_repo) == 1
    assert (design_repo / node_design.RECORD).read_bytes() == held
    assert node_design.judge(design_repo, ["src/new.ts"], ["src/old.ts", "src/new.ts", "vitest.config.ts"]) == 1
