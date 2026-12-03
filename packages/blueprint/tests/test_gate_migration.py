"""A consumer's old rendered gate (shebang recipes, no script setting) migrates by one `gate render` (shelf-geh3)."""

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

BASE = ".config/blueprint/base.just"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
_OLD_BASE = "check: lint\n\nlint:\n    #!/usr/bin/env bash\n    set -euo pipefail\n    echo lint\n"


def _old_consumer(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write(BASE, _OLD_BASE)


def test_an_old_shebang_base_is_drift_until_rendered(repo: Repo) -> None:
    _old_consumer(repo)
    assert any(BASE in line for line in render.drift(repo.root))


@needs_just
def test_rendering_an_old_shebang_base_replaces_it_with_script_recipes(repo: Repo) -> None:
    _old_consumer(repo)
    render.write(repo.root)
    text = (repo.root / BASE).read_text()
    assert gate_graph.SCRIPT_INTERPRETER in text
    assert "#!/usr/bin/env bash" not in text


@needs_just
def test_the_migrated_gate_resolves_and_passes_the_script_row(repo: Repo) -> None:
    _old_consumer(repo)
    render.write(repo.root)
    done = subprocess.run(["just", "--dry-run", "check"], cwd=repo.root, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}["gate.just-script"]
    assert row.verdict is Verdict.PASSING


@needs_just
def test_an_old_base_fails_the_script_row_before_the_render(repo: Repo) -> None:
    _old_consumer(repo)
    row = {r.id: r for r in run_audit(repo.root, concern="gate", env=repo.env).rows}["gate.just-script"]
    assert row.verdict is Verdict.FAILING
