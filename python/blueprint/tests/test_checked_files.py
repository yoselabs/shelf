from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.findings import Found
from blueprint.model_walk import walk_cache
from blueprint.stacks.node import discovery, typescript_programs
from blueprint.stacks.node.checked_files import checked_files, routed
from blueprint.stacks.node.testing import node_workspace

from blueprint import part_checks, render

if TYPE_CHECKING:
    from blueprint.testing import Repo


def test_nested_file_reports_once_and_cross_part_imports_remain_readable(repo: Repo) -> None:
    node_workspace(repo)
    with walk_cache():
        parts = discovery.parts(repo.root)
        selected = {part.folder: checked_files(repo.root, part, "lint") for part in parts}
    child = "frontend/e2e/src/value.ts"
    assert [folder for folder, files in selected.items() if child in files] == ["frontend/e2e"]
    found = Found("tsc", {("tsc:TS2322", child): ("bad child",)}, failed="config failed")
    assert not routed(found, selected["frontend"]).lines
    assert routed(found, selected["frontend"]).failed == "config failed"
    assert 'from "frontend"' in (repo.root / child).read_text()


def test_e2e_has_its_own_type_program(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(".config/blueprint/tsconfig.base.json", "{}")
    with walk_cache():
        parts = {part.folder: part for part in discovery.parts(repo.root)}
        assert "frontend/e2e/src/value.ts" not in checked_files(repo.root, parts["frontend"], "types")
        assert "frontend/e2e/src/value.ts" in checked_files(repo.root, parts["frontend/e2e"], "types")
    (repo.root / "frontend/e2e/tsconfig.json").unlink()
    with walk_cache():
        assert checked_files(repo.root, parts["frontend/e2e"], "types") == ()


@pytest.mark.parametrize("missing_types", ["", "frontend/e2e"])
def test_file_preservation_for_nested_and_sibling_workspaces(repo: Repo, missing_types: str) -> None:
    node_workspace(repo)
    repo.write(".config/blueprint/tsconfig.base.json", "{}")
    expected = {
        f"{folder}/src/value{suffix}"
        for folder, suffixes in (
            ("backend", (".ts", ".test.ts")),
            ("frontend", (".tsx", ".test.ts")),
            ("frontend/e2e", (".ts", ".test.ts")),
        )
        for suffix in suffixes
    }
    for folder in ("typescript/alpha", "typescript/beta"):
        repo.write(f"{folder}/package.json", '{"name":"' + folder.rsplit("/", 1)[-1] + '"}')
        repo.write(f"{folder}/tsconfig.json", '{"include":["src/**/*.ts"]}')
        repo.write(f"{folder}/src/value.ts", "export {};\n")
        expected.add(f"{folder}/src/value.ts")
    repo.write("typescript/pnpm-workspace.yaml", "packages: [alpha, beta]\n")
    repo.write("typescript/package.json", '{"private":true,"devDependencies":{"typescript":"7.1.2"}}')
    repo.write("typescript/alpha/scripts/check.mjs", "export const check = true;\n")
    for workspace in (".", "typescript"):
        repo.write(f"{workspace}/pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
    if missing_types:
        (repo.root / missing_types / "tsconfig.json").unlink()
    render.write(repo.root)
    with walk_cache():
        parts = discovery.parts(repo.root)
        assert [(row.part.folder, row.state) for row in part_checks.report(repo.root) if row.job == "types"] == [
            (part.folder, "missing" if part.folder == missing_types else "in place") for part in parts
        ]
        for job in ("lint", "types", "tests", "coverage minimum", "architecture", "unused code"):
            selected = [file for part in parts for file in checked_files(repo.root, part, job)]
            before = {file for file in expected if ".test." in file} if job == "tests" else set(expected)
            if job == "coverage minimum":
                before = {file for file in expected if ".test." not in file}
            if job == "lint":
                before = (
                    before
                    | {"typescript/alpha/scripts/check.mjs"}
                    | {
                        f"{folder}/{config}"
                        for folder in ("backend", "frontend", "frontend/e2e")
                        for config in ("package.json", "biome.json", "tsconfig.json", "vitest.config.ts")
                    }
                )
            if job == "types":
                before |= {f"{folder}/vitest.config.ts" for folder in ("backend", "frontend", "frontend/e2e")}
                if missing_types:
                    before = {file for file in before if not file.startswith(f"{missing_types}/")}
                    assert not checked_files(repo.root, next(part for part in parts if part.folder == missing_types), job)
            if job == "lint" and missing_types:
                before.remove(f"{missing_types}/tsconfig.json")
            assert before <= set(selected)
            assert all(selected.count(file) == 1 for file in selected)


def test_parent_program_does_not_credit_a_nested_parts_missing_type_step(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(".config/blueprint/tsconfig.base.json", "{}")
    repo.write("justfile", "check:\n    cd frontend && pnpm exec tsc --noEmit\n")
    missing = typescript_programs.measure(repo.root)
    assert (typescript_programs.RULE, "frontend/e2e/src/value.ts") in missing
    assert (typescript_programs.RULE, "frontend/src/value.tsx") not in missing


def test_direct_file_program_reads_child_imports_without_crediting_the_child(repo: Repo) -> None:
    node_workspace(repo)
    repo.write(".config/blueprint/tsconfig.base.json", "{}")
    repo.write("frontend/src/entry.ts", 'import {value} from "../e2e/src/value"; export {value};\n')
    repo.write("justfile", "check:\n    pnpm exec tsc frontend/src/entry.ts\n")
    missing = typescript_programs.measure(repo.root)
    assert (typescript_programs.RULE, "frontend/e2e/src/value.ts") in missing
    assert (typescript_programs.RULE, "frontend/src/entry.ts") not in missing
