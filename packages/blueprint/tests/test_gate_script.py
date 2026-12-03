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
    assert "lint is a bash shebang" in evidence
    assert "build is a bash shebang" in evidence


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
