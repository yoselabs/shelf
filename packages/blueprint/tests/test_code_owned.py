"""shelf-qoh5.2: every code file belongs to a module, hidden folders included.

Code is a tracked file with a code ending, or no ending and a shebang line. A file in no `[[module]]` fails on every run; the
answers are a module (no project file needed), the owner's dated override, or deletion.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import code_files
from blueprint.profile import load_state
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.model import Verdict
    from blueprint.testing import Repo

ROW = "gate.code-owned"
CONFIG = ".config/blueprint.toml"


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("tools/hooks/hook.py", "x = 1\n"),
        (".a2kay/jobs/job.py", "x = 1\n"),
        (".hidden/h.pyi", "x: int\n"),
        (".hsh/run.sh", "echo\n"),
        ("tools/hooks/pre-commit", "#!/usr/bin/env bash\necho\n"),
        ("bin/tool", "#!/usr/bin/env python3.12\n"),
        ("t/shell.bats", "echo\n"),
        ("js/x.js", "debugger;\n"),
        ("js/y.mts", "export {};\n"),
    ],
)
def test_a_code_file_in_no_module_fails_and_is_named(repo: Repo, path: str, text: str) -> None:
    repo.write(path, text)
    verdict, seen = _row(repo)
    assert verdict.value == "failing"
    assert path in seen


@pytest.mark.parametrize("path", ["a/x.zsh", "a/x.ksh", "a/x.pyw"])
def test_the_less_common_endings_are_code_too(repo: Repo, path: str) -> None:
    repo.write(path, "echo\n")
    assert _row(repo)[0].value == "failing"


@pytest.mark.parametrize(("path", "text"), [("a/x.zsh", "echo\n"), ("a/run", "#!/usr/bin/env zsh\necho\n")])
def test_zsh_which_no_linter_reads_is_an_unknown_interpreter(repo: Repo, path: str, text: str) -> None:
    repo.write(path, text)
    assert code_files.listed(repo.root, "shell") == []
    assert _row(repo)[0].value == "failing"


def test_an_executable_with_a_shebang_is_code_whatever_its_ending(repo: Repo) -> None:
    repo.write_executable("a/run.command", "#!/usr/bin/env bash\necho\n")
    assert code_files.listed(repo.root, "shell") == ["a/run.command"]


def test_a_document_or_data_file_is_no_code(repo: Repo) -> None:
    repo.write("docs/a.md", "```sh\necho\n```\n")
    repo.write("LICENSE", "text\n")
    assert _row(repo)[0].value == "not applicable"


@pytest.mark.parametrize(("path", "stack"), [(".a2kay/jobs/job.py", "python"), ("js/x.js", "node"), ("sh/run.sh", "shell")])
def test_a_module_without_a_project_file_owns_its_files_and_needs_no_mod_just(repo: Repo, path: str, stack: str) -> None:
    repo.write(path, "x = 1\n")
    repo.declare_module(path.rsplit("/", 1)[0], stack)
    assert _row(repo)[0].value == "passing"
    rows = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}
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
