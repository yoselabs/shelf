"""A consumer's old rendered gate (shebang recipes, no script setting) migrates by one `gate render` (shelf-geh3)."""

from __future__ import annotations

import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_graph, render
from blueprint.__main__ import main
from blueprint.model import Verdict
from blueprint.runner import run_audit

if TYPE_CHECKING:
    from blueprint.testing import Repo

BASE = ".config/blueprint/base.just"
needs_just = pytest.mark.skipif(shutil.which("just") is None, reason="just is not installed")
_OLD_BASES = tomllib.loads((Path(render.__file__).with_name("shebang_bases.toml")).read_text())["base"]
_OLD_BASE = _OLD_BASES[0]["body"]


def _old_consumer(repo: Repo) -> None:
    repo.write("justfile", "import '.config/blueprint/base.just'\n")
    repo.write(BASE, _OLD_BASE)


def test_an_old_shebang_base_is_drift_until_rendered(repo: Repo) -> None:
    _old_consumer(repo)
    assert any(BASE in line for line in render.drift(repo.root))


@pytest.mark.parametrize("historic", _OLD_BASES, ids=[entry["commit"] for entry in _OLD_BASES])
def test_rendering_an_old_shebang_base_replaces_it_with_script_recipes(repo: Repo, historic: dict[str, str]) -> None:
    _old_consumer(repo)
    repo.write(BASE, historic["body"])
    render.write(repo.root)
    text = (repo.root / BASE).read_text()
    assert gate_graph.SCRIPT_INTERPRETER in text
    assert "#!/usr/bin/env bash" not in text
    assert text.startswith("# rendered by `blueprint gate render` sha256=")
    assert text == render.parts(repo.root)[BASE]


@pytest.mark.parametrize("historic", _OLD_BASES, ids=[entry["commit"] for entry in _OLD_BASES])
@pytest.mark.parametrize("edit", ["body", "shebang", "crlf"])
def test_an_edited_headerless_shebang_base_refuses_every_write(
    repo: Repo, historic: dict[str, str], edit: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # shelf-nbmm.29: a shebang alone does not establish blueprint provenance.
    _old_consumer(repo)
    body = historic["body"]
    edited = {
        "body": body + "\ncustom:\n    echo mine\n",
        "shebang": body.replace("#!/usr/bin/env bash", "#!/usr/bin/env sh"),
        "crlf": body.replace("\n", "\r\n"),
    }[edit]
    (repo.root / BASE).write_bytes(edited.encode())
    before = {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()}
    assert main(["gate", "render", "--repo", str(repo.root)]) == 2
    assert "legacy part, cannot tell an edit from an update; reconcile then render" in capsys.readouterr().err
    assert {p.relative_to(repo.root): p.read_bytes() for p in repo.root.rglob("*") if p.is_file()} == before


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
