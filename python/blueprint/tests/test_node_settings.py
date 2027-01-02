from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.engine.ownership import Part
from blueprint.stacks.node.settings import resolve_settings
from blueprint.stacks.node.testing import node_workspace

from blueprint import node_test, part_checks, render

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo


def test_local_settings_win(repo: Repo) -> None:
    repo.write("biome.json", "{}")
    repo.write("frontend/biome.jsonc", '{"extends":["../biome.json"]}')
    settings = resolve_settings(repo.root, Part("frontend", "node", "."))
    config = settings.configs["lint"]
    assert (config.path, config.origin, config.base) == ("frontend/biome.jsonc", "local", "frontend")


def test_workspace_settings_retain_their_path_base(repo: Repo) -> None:
    repo.write("web/.dependency-cruiser.cjs", 'module.exports={options:{tsConfig:{fileName:"tsconfig.json"}}};')
    repo.write("web/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:87}}}};")
    repo.write("web/tsconfig.json", '{"extends":"./base.json","include":["src/**/*.ts"]}')
    settings = resolve_settings(repo.root, Part("web/frontend", "node", "web"))
    assert [(value.origin, value.base) for value in settings.configs.values()] == [("workspace", "web")] * 3
    assert settings.thresholds == {"lines": 87}
    assert settings["architecture"] == "web/.dependency-cruiser.cjs"


@pytest.mark.parametrize("include", ["backend/src/**/*.ts", "frontend/e2e/**/*.ts"])
def test_workspace_program_does_not_replace_a_nested_parts_own_program(repo: Repo, include: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    repo.write("tsconfig.json", '{"include":["' + include + '"]}')
    (repo.root / "frontend/e2e/tsconfig.json").unlink()
    render.write(repo.root)
    assert "\ntypes:" not in (repo.root / ".config/blueprint/modules/e2e.just").read_text()
    assert [(row.part.folder, row.state) for row in part_checks.report(repo.root) if row.job == "types"] == [
        ("backend", "in place"),
        ("frontend", "in place"),
        ("frontend/e2e", "missing"),
    ]


@pytest.mark.parametrize(
    "config",
    [
        'export default {test:{coverage:{provider:"v8"}}}; // thresholds: {lines:90}',
        'export default {test:{coverage:{thresholds:{lines:"90"}}}};',
        "export default {test:{coverage:{thresholds:{lines:0}}}};",
        "export default {test:{coverage:{thresholds:{lines:101}}}};",
        "export default {coverage:{thresholds:{lines:90}}};",
        "export default makeConfig();",
    ],
)
def test_missing_local_threshold_is_not_proved_by_a_keyword(repo: Repo, config: str) -> None:
    repo.write("vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90}}}};")
    repo.write("frontend/vitest.config.ts", config)
    settings = resolve_settings(repo.root, Part("frontend", "node", "."))
    assert settings.thresholds == {}
    assert settings.configs["tests"].origin == "local"


def test_threshold_numbers_and_native_inheritance_are_preserved(repo: Repo) -> None:
    text = 'export default {test:{coverage:{include:["src/**"],thresholds:{lines:91,branches:92,functions:93,statements:94}}}};'
    repo.write("frontend/vitest.config.ts", text)
    repo.write("frontend/tsconfig.json", '{"extends":"../shared/tsconfig.json"}')
    settings = resolve_settings(repo.root, Part("frontend", "node", "."))
    assert settings.thresholds == {"lines": 91, "branches": 92, "functions": 93, "statements": 94}
    assert settings["types"] == "frontend/tsconfig.json"
    assert (repo.root / settings["tests"]).read_text() == text


@pytest.mark.parametrize("lock", ["shared", "own"])
def test_shared_settings_are_gate_inputs_and_keep_native_command_bases(repo: Repo, lock: str) -> None:
    repo.write("web/package.json", '{"private":true}')
    repo.write("web/pnpm-workspace.yaml", "packages: [frontend]\n")
    repo.write("web/pnpm-lock.yaml", "")
    repo.write("web/frontend/package.json", '{"name":"frontend"}')
    if lock == "own":
        repo.write("web/frontend/pnpm-lock.yaml", "")
    repo.write("web/frontend/src/a.ts", "export {};\n")
    repo.write("web/frontend/src/a.test.ts", 'import {test} from "vitest"; test("owned", () => {});')
    repo.write("web/tsconfig.json", '{"include":["frontend/src/**"]}')
    repo.write("web/.dependency-cruiser.cjs", "module.exports={};")
    repo.write("web/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90}}}};")
    rendered = render.parts(repo.root)
    body = rendered[".config/blueprint/modules/frontend.just"]
    assert "blueprint gate folder-arch --repo ../.." in body
    inputs = rendered[render.INPUTS_PART]
    for path in ("web/tsconfig.json", "web/.dependency-cruiser.cjs", "web/vitest.config.ts"):
        assert path in inputs
    commands: list[list[str]] = []

    def execute(command: list[str], cwd: Path) -> int:
        assert cwd == repo.root / "web/frontend"
        scoped = (repo.root / command[command.index("--config") + 1]).read_text()
        assert str(repo.root / "web/vitest.config.ts") in scoped
        assert str(repo.root / "web") in scoped
        commands.append(command)
        report = next(word.partition("=")[2] for word in command if word.startswith("--outputFile.json="))
        (repo.root / report).write_text('{"numPassedTests":1,"numFailedTests":0}')
        return 0

    assert node_test.run(repo.root, "web/frontend", coverage=True, whole=True, changed=(), execute=execute) == 0
    assert "--passWithNoTests=false" in commands[0]


def test_dynamic_vitest_configuration_is_resolved_by_its_installed_loader(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("backend/package.json", '{"name":"backend"}')
    repo.write("backend/vitest.config.ts", "export default defineConfig({plugins:[plugin()],test:{coverage:{thresholds:{lines:91}}}});")
    repo.write_executable("../bin/pnpm", '#!/bin/sh\necho \'BLUEPRINT_CONFIG:{"test":{"coverage":{"thresholds":{"lines":91}}}}\'\n')
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert resolve_settings(repo.root, Part("backend", "node", "")).thresholds == {"lines": 91}


@pytest.mark.parametrize("origin", ["local", "workspace"])
@pytest.mark.parametrize("global_keys", ["", "lines:91,"])
def test_glob_thresholds_keep_full_run_coverage_and_prove_the_minimum(repo: Repo, global_keys: str, origin: str) -> None:
    node_workspace(repo)
    repo.write("pnpm-lock.yaml", "")
    repo.write(".config/blueprint.toml", "[gate]\nrelease-gate = true\n")
    config = "backend/vitest.config.ts" if origin == "local" else "vitest.config.ts"
    if origin == "workspace":
        (repo.root / "backend/vitest.config.ts").unlink()
    pattern = "src/**" if origin == "local" else "backend/src/**"
    repo.write(config, "export default {test:{coverage:{thresholds:{" + global_keys + '"' + pattern + '":{lines:100}}}}};')
    render.write(repo.root)
    body = (repo.root / ".config/blueprint/modules/backend.just").read_text()
    assert "blueprint.node_test --coverage --all" in body
    row = next(row for row in part_checks.report(repo.root) if row.part.folder == "backend" and row.job == "coverage minimum")
    assert row.state == "in place", row.evidence
    assert "src/**" in row.evidence
    if origin == "workspace":

        def execute(argv: list[str], cwd: Path) -> int:
            assert argv[argv.index("--config") + 1] == str(repo.root / config)
            report = next(word.partition("=")[2] for word in argv if word.startswith("--outputFile.json="))
            (repo.root / report).write_text('{"numPassedTests":1,"numFailedTests":0}')
            return 0

        assert node_test.run(repo.root, ".", coverage=True, whole=True, changed=None, execute=execute) == 0


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("9_0", 90), ("0x5A", 90), ("9e1", 90), ("0b1011010", 90), ("0o132", 90), ("-90_0", -900)],
)
def test_js_numeric_literals_do_not_hide_thresholds(repo: Repo, literal: str, expected: float) -> None:
    node_workspace(repo)
    repo.write("backend/vitest.config.ts", "export default {test:{testTimeout:20_000,coverage:{thresholds:{lines:" + literal + "}}}};")
    settings = resolve_settings(repo.root, Part("backend", "node", "."))
    assert settings.thresholds == {"lines": expected}, settings.coverage_evidence


def test_unprovable_numeric_expression_is_resolved_by_vite(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    node_workspace(repo)
    repo.write("backend/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90_0 / 10}}}};")
    repo.write_executable("../bin/pnpm", '#!/bin/sh\necho \'BLUEPRINT_CONFIG:{"test":{"coverage":{"thresholds":{"lines":90}}}}\'\n')
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert resolve_settings(repo.root, Part("backend", "node", ".")).thresholds == {"lines": 90}
