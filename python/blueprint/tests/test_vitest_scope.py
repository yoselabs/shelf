from __future__ import annotations

import json
import subprocess
from contextlib import ExitStack
from typing import TYPE_CHECKING

import pytest
from blueprint.part_checks import report
from blueprint.stacks.node.design_rules.node_coverage_sources import scan
from blueprint.stacks.node.job_configs import knip_config
from blueprint.stacks.node.part_scope import configured_parts
from blueprint.stacks.node.testing import node_workspace
from blueprint.stacks.node.vitest_scope import scoped_suite

if TYPE_CHECKING:
    from blueprint.testing import Repo


@pytest.mark.parametrize("job", ["tests", "unused code"])
def test_running_tools_do_not_add_generated_configs_to_authored_inputs(repo: Repo, job: str) -> None:
    node_workspace(repo)
    repo.write(".gitignore", ".cache/\n")
    before = repo.git("ls-files", "--others", "--exclude-standard").splitlines()
    with ExitStack() as active:
        if job == "tests":
            suite = active.enter_context(scoped_suite(repo.root, "frontend"))
            written = repo.root / suite.options[suite.options.index("--config") + 1]
        else:
            parts = configured_parts(repo.root)
            part = next(part for part in parts if part.folder == "frontend")
            written = repo.root / active.enter_context(knip_config(repo.root, part, parts))
        assert written.is_file()
        assert repo.git("ls-files", "--others", "--exclude-standard").splitlines() == before
    assert not written.exists()


def test_parent_never_executes_child_tests_and_each_part_uses_its_own_floor(repo: Repo) -> None:
    node_workspace(repo)
    for folder, floor in (("backend", "91"), ("frontend", "92"), ("frontend/e2e", "93")):
        with scoped_suite(repo.root, folder) as suite:
            assert suite.required
            wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
            assert str(repo.root / folder / "vitest.config.ts") in wrapper
            assert floor in (repo.root / folder / "vitest.config.ts").read_text()
            if folder == "frontend":
                assert "e2e/**" in wrapper
            assert suite.coverage_sources == (f"{folder}/src/value" + (".tsx" if folder == "frontend" else ".ts"),)


def test_removing_thresholds_leaves_missing_evidence_and_related_runs_have_no_coverage(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/vitest.config.ts", 'export default {test:{coverage:{provider:"v8"}}};')
    row = next(row for row in report(repo.root) if row.part.folder == "frontend" and row.job == "coverage minimum")
    assert row.state == "missing"
    with scoped_suite(repo.root, "frontend", "related") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert '"enabled": false' in wrapper


def test_parent_exclusions_follow_the_effective_config_root_and_test_directory(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/vitest.config.ts", 'export default {root:"src",test:{dir:"..",include:["**/*.test.ts"]}};')
    with scoped_suite(repo.root, "frontend") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert "config.root ?? '.'" in wrapper
        assert "resolve(root, test.dir ?? '.')" in wrapper
        assert "relative(directory, resolve(" in wrapper
        assert "e2e/**" in wrapper


def test_coverage_sources_use_the_same_inline_config_as_execution(repo: Repo) -> None:
    node_workspace(repo)
    (repo.root / "frontend/vitest.config.ts").unlink()
    (repo.root / "frontend/vite.config.ts").unlink()
    repo.write(
        "frontend/package.json",
        json.dumps({"name": "frontend", "vitest": {"test": {"coverage": {"include": ["src/**"], "thresholds": {"lines": 92}}}}}),
    )
    files = ["frontend/src/value.tsx", "frontend/e2e/src/value.ts"]
    assert not scan(repo.root, files, files, [])
    with scoped_suite(repo.root, "frontend") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert '"lines": 92' in wrapper


def test_coverage_includes_are_relative_to_the_effective_vitest_root(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("frontend/vitest.config.ts", 'export default {root:"src",test:{coverage:{thresholds:{lines:92}}}};')
    with scoped_suite(repo.root, "frontend") as suite:
        path = repo.root / suite.options[suite.options.index("--config") + 1]
        code = f"import config from {json.dumps(path.as_uri())}; process.stdout.write(JSON.stringify(await config({{}})));"
        done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=repo.root, capture_output=True, text=True, check=True)
        settings = json.loads(done.stdout)
        assert settings["root"] == str(repo.root / "frontend/src")
        assert settings["test"]["coverage"]["include"] == ["value.tsx"]
        assert settings["test"]["coverage"]["thresholds"] == {"lines": 92}


def test_custom_and_in_source_tests_cannot_collect_another_parts_sources(repo: Repo) -> None:
    node_workspace(repo)
    repo.write("vitest.config.ts", 'export default {test:{include:["**/*.ts"],includeSource:["**/*.tsx"]}};')
    (repo.root / "frontend/e2e/vitest.config.ts").unlink()
    with scoped_suite(repo.root, "frontend/e2e") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert '"frontend/src/value.tsx"' in wrapper
        assert suite.coverage_sources == ("frontend/e2e/src/value.ts",)


def test_project_containers_fall_back_to_native_execution_without_flattening(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(
        "frontend/vitest.config.ts",
        'export default {test:{projects:[{test:{name:"browser",environment:"jsdom",include:["src/**/*.test.ts"]}}]}};',
    )
    with scoped_suite(repo.root, "frontend") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert "cannot prove test ownership" in wrapper
    with scoped_suite(repo.root, "frontend", "related") as suite:
        wrapper = (repo.root / suite.options[suite.options.index("--config") + 1]).read_text()
        assert '"enabled": false' in wrapper
