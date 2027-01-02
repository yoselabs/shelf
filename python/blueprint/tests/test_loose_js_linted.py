from __future__ import annotations

import json
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint.concerns.mise import tool_pins
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.stacks.node import gate_js

from blueprint import render

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo


def _ui(repo: Repo) -> None:
    repo.write("ui/package.json", '{"name":"ui"}')
    repo.write("ui/pnpm-lock.yaml", "")
    repo.write("ui/biome.json", "{}")
    repo.write("ui/a.ts", "export {};\n")
    repo.declare_module("ui")


def test_the_files_are_every_javascript_file_outside_the_module_that_lints_itself(repo: Repo) -> None:
    _ui(repo)
    for path in ("js/x.js", ".hweb/y.mjs", "web/package.json.js", "tools/z.tsx"):
        repo.write(path, "export {};\n")
    assert gate_js.loose(repo.root) == [".hweb/y.mjs", "js/x.js", "tools/z.tsx", "web/package.json.js"]


def test_loose_javascript_renders_a_step_with_a_whole_form_and_its_inputs(repo: Repo) -> None:
    repo.write("js/x.js", "export {};\n")
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.blueprint.gate]\nrelease-gate = true\n')
    parts = render.parts(repo.root)
    assert "blueprint gate js-lint" in parts[".config/blueprint/js.just"]
    base = parts[".config/blueprint/base.just"]
    assert '"js-lint"' in base
    assert '"js-lint-all"' in base
    inputs = tomllib.loads(parts[".config/blueprint/step-inputs.toml"])["js-lint"]
    assert any(fnmatchcase("js/x.js", glob) for glob in inputs)


def test_no_loose_javascript_no_step(repo: Repo) -> None:
    _ui(repo)
    assert ".config/blueprint/js.just" not in render.parts(repo.root)


def test_biome_is_given_each_file_and_the_engines_settings(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("js/x.js", "debugger;\n")
    out = tmp_path / "argv"
    copy = f'for a in "$@"; do case $a in --config-path=*) cp "${{a#*=}}/biome.json" {out}.json;; esac; done'
    said = '{"diagnostics": [{"category": "lint/suspicious/noDebugger", "message": "m", "location": {"path": "js/x.js"}}]}'
    script = f'#!/bin/sh\nprintf "%s\\n" "$@" > {out}\n{copy}\necho \'{said}\'\nexit 1\n'
    repo.write_executable("../bin/biome", script)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert gate_js.js_lint(repo.root, whole=True) == 1
    argv = out.read_text().split()
    assert argv[0] == "ci"
    assert argv[-1] == "js/x.js"
    assert json.loads((tmp_path / "argv.json").read_text())["linter"]["enabled"] is True


def _fake_tools(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: str) -> Path:
    seen = tmp_path / "seen.json"
    copy = f'for a in "$@"; do last=$a; done; cp "$last" {seen}'
    repo.write_executable("../bin/biome", "#!/bin/sh\necho '{\"diagnostics\": []}'\n")
    repo.write_executable("../bin/tsc", f'#!/bin/sh\n{copy}\nprintf "%b" "{error}"\nexit {2 if error else 0}\n')
    monkeypatch.setenv("PATH", repo.env["PATH"])
    return seen


def test_loose_typescript_is_type_checked_under_the_floor(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("tools/z.ts", "export const n: number = 1;\n")
    repo.write("tools/own/tsconfig.json", '{"compilerOptions": {"types": []}}')
    repo.write("tools/own/y.tsx", "export {};\n")
    seen = _fake_tools(repo, monkeypatch, tmp_path, "tools/z.ts(1,7): error TS2322: no\\n")
    assert gate_js.js_lint(repo.root, whole=True) == 1
    assert json.loads(seen.read_text())["compilerOptions"]["noEmit"] is True
    assert json.loads(seen.read_text())["files"]


def test_an_error_in_a_file_the_step_was_not_given_is_not_its_finding(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("tools/z.ts", "export {};\n")
    _fake_tools(repo, monkeypatch, tmp_path, "ui/a.ts(1,7): error TS2322: no\\n")
    assert gate_js.js_lint(repo.root, whole=True) == 0


def test_plain_javascript_runs_no_type_checker(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("js/x.js", "export {};\n")
    seen = _fake_tools(repo, monkeypatch, tmp_path, "")
    assert gate_js.js_lint(repo.root, whole=True) == 0
    assert not seen.exists()


def test_loose_typescript_asks_for_a_pinned_compiler(repo: Repo) -> None:
    repo.write("tools/z.ts", "export {};\n")
    ctx = Context(repo=repo.root, profile=detect(repo.root, load_state(repo.root)), env=dict(repo.env))
    assert "typescript" in tool_pins.needed(ctx)


def test_a_nested_biome_config_is_kept_out_of_the_loose_run(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("js/x.js", "export {};\n")
    out = tmp_path / "config.json"
    copy = f'for a in "$@"; do case $a in --config-path=*) cp "${{a#*=}}/biome.json" {out};; esac; done'
    repo.write_executable("../bin/biome", f"#!/bin/sh\n{copy}\necho '{{\"diagnostics\": []}}'\n")
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert gate_js.js_lint(repo.root, whole=True) == 0
    assert "!!**/biome.jsonc" in json.loads(out.read_text())["files"]["includes"]


def test_loose_typescript_sees_the_types_installed_above_it(repo: Repo, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    repo.write("tools/z.ts", "export {};\n")
    repo.write("tools/node_modules/@types/node/index.d.ts", "")
    seen = _fake_tools(repo, monkeypatch, tmp_path, "")
    assert gate_js.js_lint(repo.root, whole=True) == 0
    roots = json.loads(seen.read_text())["compilerOptions"]["typeRoots"]
    assert roots == [str(repo.root.resolve() / "tools/node_modules/@types")]
