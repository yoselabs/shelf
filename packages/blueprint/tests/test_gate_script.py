"""`[script]` under one strict `set script-interpreter`: a bash recipe needs no shebang header written by hand (shelf-zc4m.4).

The blueprint renders the setting into `base.just` (and a node module's body); `gate.just-script` fails a gate that keeps shebang
recipes, or that names `[script('bash')]` where pipefail would be off.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_graph, render
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "gate.just-script"
SETTING = gate_graph.SCRIPT_INTERPRETER
BASE = ".config/blueprint/base.just"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
_SHEBANG = "check: lint\n\nlint:\n    #!/usr/bin/env bash\n    echo lint\n\nbuild:\n    #!/usr/bin/env bash\n    echo build\n"


def _row(repo: Repo) -> tuple[Verdict, str]:
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}[ROW]
    return row.verdict, f"{row.evidence} {row.remediation}"


@needs_just
def test_a_gate_with_shebang_recipes_fails_naming_each(repo: Repo) -> None:
    repo.write("justfile", _SHEBANG)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint is a shell shebang" in evidence
    assert "build is a shell shebang" in evidence


@needs_just
def test_a_script_gate_with_the_interpreter_setting_passes(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\ncheck: lint\n\n[script]\nlint:\n    echo lint\n")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_script_bash_without_the_setting_fails(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\n[script('bash')]\nlint:\n    echo lint\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint is `[script('bash')]`" in evidence


@needs_just
def test_a_python_shebang_is_not_a_bash_script(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\nlint:\n    #!/usr/bin/env python3\n    print('lint')\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_a_repo_with_no_gate_is_not_judged(repo: Repo) -> None:
    assert _row(repo)[0] is not Verdict.FAILING


@needs_just
def test_the_setting_in_an_imported_part_counts(repo: Repo) -> None:
    repo.write("justfile", "import 'base.just'\n")
    repo.write("base.just", f"{SETTING}\n\ncheck: lint\n\n[script('bash')]\nlint:\n    echo lint\n")
    assert _row(repo)[0] is Verdict.PASSING


def test_rendered_parts_hold_no_shebang_recipe(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    parts = render.parts(repo.root)
    assert not [path for path, text in parts.items() if "#!/usr/bin/env bash" in text]
    assert SETTING in parts[BASE]


def test_a_repo_that_declares_its_own_interpreter_gets_none_rendered(repo: Repo) -> None:
    repo.write("justfile", "set script-interpreter := ['sh', '-eu']\nimport '.config/blueprint/base.just'\n")
    assert "set script-interpreter" not in render.parts(repo.root)[BASE]


@needs_just
def test_the_rendered_gate_resolves_and_passes_the_row(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_a_script_recipe_fails_a_pipe_that_script_bash_would_let_through(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\n[script]\nstrict:\n    false | true\n    echo after\n")
    done = subprocess.run(["just", "strict"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode != 0
    assert "after" not in done.stdout


_MODULE_ROOT = "set script-interpreter := ['bash', '-euo', 'pipefail']\n\nmod frontend 'frontend/mod.just'\n\ncheck:\n    true\n"


@needs_just
def test_a_module_is_judged_by_its_own_setting_not_the_roots(repo: Repo) -> None:
    repo.write("justfile", _MODULE_ROOT)
    repo.write("frontend/mod.just", "[script('bash')]\nlint:\n    echo lint\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "frontend::lint" in evidence
    assert "module frontend" in evidence


@needs_just
def test_a_module_with_its_own_setting_passes(repo: Repo) -> None:
    repo.write("justfile", _MODULE_ROOT)
    repo.write("frontend/mod.just", f"{SETTING}\n\n[script('bash')]\nlint:\n    echo lint\n")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_a_module_declared_in_an_imported_part_reads_its_path_from_that_part(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\nimport '.config/blueprint/node.just'\n\ncheck:\n    true\n")
    repo.write(".config/blueprint/node.just", "mod frontend '../../frontend/mod.just'\n")
    repo.write("frontend/mod.just", "import '../.config/blueprint/modules/frontend.just'\n")
    repo.write(".config/blueprint/modules/frontend.just", "[script]\nlint:\n    echo lint\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "frontend::lint is `[script]`" in evidence


@needs_just
def test_a_bare_script_with_no_setting_runs_justs_default_sh_and_fails(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\n[script]\nlint:\n    echo lint\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "lint is `[script]`" in evidence


@needs_just
def test_a_python_script_needs_no_shell_setting(repo: Repo) -> None:
    repo.write("justfile", "check: lint\n\n[script('python3')]\nlint:\n    print('x')\n")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_an_sh_shebang_recipe_is_flagged_and_a_zsh_one_is_not(repo: Repo) -> None:
    repo.write("justfile", "check: a\n\na:\n    #!/bin/sh\n    echo a\n\nb:\n    #!/usr/bin/env zsh\n    echo b\n")
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "a is a shell shebang" in evidence
    assert "b is" not in evidence


def _node_module(repo: Repo, mod_just: str | None) -> None:
    repo.write("ui/package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write("ui/pnpm-lock.yaml", "")
    repo.write("ui/biome.json", "{}")
    repo.declare_module("ui")
    if mod_just is not None:
        repo.write("ui/mod.just", mod_just)
    repo.write("justfile", "import '.config/blueprint/base.just'\nimport '.config/blueprint/node.just'\n")


def test_a_module_body_declares_the_interpreter_when_its_mod_just_sets_none(repo: Repo) -> None:
    _node_module(repo, "import '../.config/blueprint/modules/ui.just'\n")
    assert SETTING in render.parts(repo.root)[".config/blueprint/modules/ui.just"]


@needs_just
def test_a_module_whose_mod_just_sets_its_own_interpreter_gets_none_rendered_and_just_accepts_it(repo: Repo) -> None:
    own = "set script-interpreter := ['bash', '-eu']\nimport '../.config/blueprint/modules/ui.just'\n"
    _node_module(repo, own)
    assert "set script-interpreter" not in render.parts(repo.root)[".config/blueprint/modules/ui.just"]
    render.write(repo.root)
    done = subprocess.run(["just", "--dump"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


@needs_just
def test_the_comment_that_mentions_the_setting_is_not_a_declaration(repo: Repo) -> None:
    _node_module(repo, "# set script-interpreter := ['sh']\nimport '../.config/blueprint/modules/ui.just'\n")
    assert SETTING in render.parts(repo.root)[".config/blueprint/modules/ui.just"]


# --- module path edges (shelf-jnzh) ------------------------------------------------------------------------------------------------

_BASH = "[script('bash')]\nlint:\n    echo lint\n"


@needs_just
def test_a_module_at_a_custom_path_is_judged_by_that_file(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\nmod web 'custom/path.just'\n\ncheck:\n    true\n")
    repo.write("custom/path.just", _BASH)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "web::lint" in evidence
    repo.write("custom/path.just", f"{SETTING}\n\n{_BASH}")
    assert _row(repo)[0] is Verdict.PASSING


@needs_just
def test_a_nested_module_is_judged_by_its_own_file_not_its_parents(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\nmod a 'a/mod.just'\n\ncheck:\n    true\n")
    repo.write("a/mod.just", f"{SETTING}\n\nmod b 'b/mod.just'\n")
    repo.write("a/b/mod.just", _BASH)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "a::b::lint" in evidence
    assert "module a::b" in evidence


@needs_just
def test_two_module_files_of_one_basename_are_judged_apart(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\nmod web 'web/ui/mod.just'\nmod admin 'admin/ui/mod.just'\n\ncheck:\n    true\n")
    repo.write("web/ui/mod.just", f"{SETTING}\n\n{_BASH}")
    repo.write("admin/ui/mod.just", _BASH)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "admin::lint" in evidence
    assert "web::lint" not in evidence


@needs_just
def test_a_module_file_in_the_repo_root_is_judged_by_its_own_setting(repo: Repo) -> None:
    repo.write("justfile", f"{SETTING}\n\nmod tools 'mod.just'\n\ncheck:\n    true\n")
    repo.write("mod.just", _BASH)
    verdict, evidence = _row(repo)
    assert verdict is Verdict.FAILING
    assert "module tools" in evidence


def test_a_node_folder_at_the_root_renders_flat_under_the_roots_setting(repo: Repo) -> None:
    _node_module_at_root(repo)
    parts = render.parts(repo.root)
    assert not [path for path in parts if path.startswith(".config/blueprint/modules/")]
    assert SETTING in parts[BASE]


def _node_module_at_root(repo: Repo) -> None:
    repo.write("package.json", '{"devDependencies":{"vitest":"1"}}')
    repo.write("pnpm-lock.yaml", "")
    repo.write("biome.json", "{}")
    repo.declare_module(".")
    repo.write("justfile", "import '.config/blueprint/base.just'\nimport '.config/blueprint/node.just'\n")
