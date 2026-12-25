"""shelf-qoh5.2: JavaScript no node module's own recipes read is linted by Biome, under the engine's settings."""

from __future__ import annotations

import json
import tomllib
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from blueprint import gate_js, render

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo


def _ui(repo: Repo) -> None:
    """A node module with a lockfile and a biome config: its own `lint` recipe reads it."""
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
    script = f'#!/bin/sh\nprintf "%s\\n" "$@" > {out}\n{copy}\nexit 1\n'
    repo.write_executable("../bin/biome", script)
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert gate_js.js_lint(repo.root, whole=True) == 1
    argv = out.read_text().split()
    assert argv[:2] == ["ci", "--error-on-warnings"]
    assert argv[-1] == "js/x.js"
    assert json.loads((tmp_path / "argv.json").read_text())["linter"]["enabled"] is True
