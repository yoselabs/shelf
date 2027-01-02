from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

import pytest
from blueprint.profile import load_state
from blueprint.runner import run
from blueprint.stacks.node.testing import node_workspace

from blueprint import code_files, comment_sources, hidden_files

if TYPE_CHECKING:
    from blueprint.model import Verdict
    from blueprint.testing import Repo

ROW = "gate.code-owned"
CONFIG = ".config/blueprint.toml"


def test_discovered_node_parts_own_code_while_manifestless_parts_remain_declared(repo: Repo) -> None:
    node_workspace(repo)
    assert _row(repo)[0].value == "passing"
    repo.write("shipped/main.js", "export {};\n")
    repo.declare_module("shipped")
    assert _row(repo)[0].value == "passing"


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


def test_a_code_file_in_no_module_fails_and_is_named(repo: Repo) -> None:
    files = {
        "tools/hooks/hook.py": "x = 1\n",
        ".a2kay/jobs/job.py": "x = 1\n",
        ".hidden/h.pyi": "x: int\n",
        ".hsh/run.sh": "echo\n",
        "tools/hooks/pre-commit": "#!/usr/bin/env bash\necho\n",
        "bin/tool": "#!/usr/bin/env python3.12\n",
        "t/shell.bats": "echo\n",
        "js/x.js": "debugger;\n",
        "js/y.mts": "export {};\n",
    }
    for path, text in files.items():
        repo.write(path, text)
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert all(path in seen for path in files)


def test_the_less_common_endings_are_code_too(repo: Repo) -> None:
    paths = ("a/x.zsh", "a/x.ksh", "a/x.pyw")
    for path in paths:
        repo.write(path, "echo\n")
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert all(path in seen for path in paths)


def test_zsh_which_no_linter_reads_is_an_unknown_interpreter(repo: Repo) -> None:
    repo.write("a/x.zsh", "echo\n")
    repo.write("a/run", "#!/usr/bin/env zsh\necho\n")
    assert code_files.listed(repo.root, "shell") == []
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert "a/x.zsh" in seen
    assert "a/run" in seen


def test_an_executable_with_a_shebang_is_code_whatever_its_ending(repo: Repo) -> None:
    repo.write_executable("a/run.command", "#!/usr/bin/env bash\necho\n")
    assert code_files.listed(repo.root, "shell") == ["a/run.command"]


def test_a_document_or_data_file_is_no_code(repo: Repo) -> None:
    repo.write("docs/a.md", "```sh\necho\n```\n")
    repo.write("LICENSE", "text\n")
    assert _row(repo)[0].value == "not applicable"


def test_a_module_without_a_project_file_owns_its_files_and_needs_no_mod_just(repo: Repo) -> None:
    for path, stack in ((".a2kay/jobs/job.py", "python"), ("js/x.js", "node"), ("sh/run.sh", "shell")):
        repo.write(path, "x = 1\n")
        repo.declare_module(path.rsplit("/", 1)[0], stack)
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    assert rows["gate.code-owned"].verdict.value == "passing"
    assert rows["gate.module-declared"].verdict.value == "passing"


def test_the_root_module_owns_hidden_folders_and_any_module_owns_shell(repo: Repo) -> None:
    repo.write(".hidden/h.py", "x = 1\n")
    repo.write("deep/run.sh", "echo\n")
    repo.declare_module(".", "python")
    assert _row(repo)[0].value == "passing"


def test_a_module_of_another_language_does_not_own_a_file(repo: Repo) -> None:
    repo.write("tools/x.js", "debugger;\n")
    repo.declare_module("tools", "python")
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert "tools/x.js" in seen


def test_one_folder_may_hold_a_module_per_language(repo: Repo) -> None:
    repo.write("tools/x.js", "debugger;\n")
    repo.write("tools/x.py", "x = 1\n")
    repo.declare_module("tools", "python")
    repo.declare_module("tools", "node")
    assert not load_state(repo.root).problems
    assert _row(repo)[0].value == "passing"


def test_the_same_folder_and_stack_twice_is_a_problem(repo: Repo) -> None:
    repo.declare_module("tools", "shell")
    repo.declare_module("tools", "shell")
    assert any("declared twice" in p for p in load_state(repo.root).problems)


def test_an_unknown_interpreter_is_code_no_linter_reads_so_a_module_is_not_enough(repo: Repo) -> None:
    repo.write("x/run", "#!/usr/bin/env ruby\n")
    repo.declare_module(".", "python")
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert "x/run" in seen


def test_blueprints_own_rendered_folder_needs_no_module(repo: Repo) -> None:
    repo.write(".config/blueprint/workspace-init", "#!/bin/sh\n")
    assert _row(repo)[0].value == "passing"
    assert code_files.listed(repo.root, "shell") == [".config/blueprint/workspace-init"]


def test_a_symlink_and_an_ignored_file_are_no_code(repo: Repo) -> None:
    repo.write("a/x.py", "x = 1\n")
    (repo.root / "link.py").symlink_to("a/x.py")
    repo.write(".gitignore", "build/\n")
    repo.write("build/g.py", "x = 1\n")
    assert code_files.listed(repo.root, "python") == ["a/x.py"]


_OVERRIDE = '[[override]]\nid = "gate.code-owned"\nscope = "gen/*"\nreason = "generated"\nexpires = 2999-01-01\n'


@pytest.mark.parametrize(
    ("yes", "excepted"),
    [('decided_by = "owner"\nconfirmed_on = 2026-01-01\n', True), ('decided_by = "agent"\n', False)],
)
def test_only_the_owners_dated_yes_excepts_a_file(repo: Repo, yes: str, excepted: bool) -> None:
    repo.write("gen/a.py", "x = 1\n")
    repo.write(CONFIG, _OVERRIDE + yes)
    assert _row(repo)[0].value == ("passing" if excepted else "failing")
    assert code_files.listed(repo.root, "python") == ([] if excepted else ["gen/a.py"])


@pytest.mark.parametrize(
    ("build", "proof", "excluded"),
    [
        ("frontend/dist", "complete", True),
        ("frontend/src-gen", "complete", True),
        ("backend/src/pkg/static", "complete", True),
        ("backend/src", "complete", False),
        ("backend/src/pkg", "complete", False),
        ("frontend/dist", "no-vite", False),
        ("frontend/dist", "no-lock", False),
        ("frontend/dist", "unselected", True),
        ("frontend/src", "complete", False),
        ("frontend/src/nested", "complete", False),
        ("frontend/tests", "complete", False),
        ("frontend", "complete", False),
        ("frontend/dist", "symlink", False),
    ],
)
@pytest.mark.parametrize("claim", ["module", "generated"])
def test_build_claims_need_one_proof_for_every_scan(repo: Repo, build: str, proof: str, claim: str, *, excluded: bool) -> None:
    declaration = '[[module]]\npath = "frontend"\nstack = "node"\nbuild = "' + build + '"\n'
    if claim == "generated":
        declaration = f'[[gate.generated]]\nname = "page"\nproject = "frontend"\noutputs = ["{build}"]\n'
    repo.write(CONFIG, declaration)
    repo.write("frontend/package.json", "{}")
    repo.write("frontend/mod.just", "")
    if proof != "no-lock":
        repo.write("frontend/pnpm-lock.yaml", "")
    if proof != "no-vite":
        repo.write("frontend/vite.config.ts", "export default {}\n")
    if proof == "unselected":
        repo.declare_module("aaa")
        repo.write("aaa/pnpm-lock.yaml", "")
    repo.write("frontend/src/authored.ts", "export {}\n")
    if build.startswith("backend/"):
        repo.declare_module("backend", "python")
        repo.write("backend/src/pkg/__init__.py", "")
    if proof == "symlink":
        (repo.root / build).symlink_to("src", target_is_directory=True)
    target = "frontend/src/authored.ts" if proof == "symlink" else f"{build}/authored.ts"
    repo.write(target, "// authored\nexport {}\n")
    subject = "src" if proof == "symlink" else posixpath.relpath(build, "frontend") if build != "frontend" else "**"
    repo.write("frontend/biome.json", '{"files":{"includes":["**","!' + subject + '"]}}')
    assert (target not in (code_files.listed(repo.root, "node") or [])) is excluded
    assert (target not in comment_sources.code(repo.root)) is excluded
    assert (not hidden_files.found(repo.root)) is excluded
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
    row = rows["gate.module-declared"]
    assert row.verdict.is_bad is (not excluded), row.evidence
    if not excluded:
        assert build in row.evidence
