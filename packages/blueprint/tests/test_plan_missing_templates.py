"""A missing template package during the plan is a named error with its fix, never a false `legacy part blocked` row (shelf-nbmm.184)."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from blueprint import status, template
from blueprint.testing import run_cli

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from blueprint.testing import Repo

PY = '[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n'
_BLOCK = "<!-- blueprint:begin -->\n<!-- blueprint:end -->\n"


def _legacy_repo(repo: Repo) -> None:
    repo.write("pyproject.toml", PY)
    repo.write("uv.lock", "version = 1\n")
    repo.write(".config/blueprint.toml", "")
    repo.write("AGENTS.md", _BLOCK)
    repo.write(".config/blueprint/base.just", "check:\n    echo the old hand-copied base\n")
    repo.commit()


def test_a_missing_template_package_names_the_error_and_the_fix_not_a_blocked_row(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _legacy_repo(repo)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    done = run_cli(["--repo", str(repo.root)], cwd=repo.root)
    assert done.returncode == 3
    assert "any-knowledge is missing from this environment" in done.stderr
    assert "uv sync --locked" in done.stderr
    assert "legacy part" not in done.stdout
    assert "blocked" not in done.stdout


def test_apply_with_a_missing_template_package_writes_nothing_and_names_the_error(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    _legacy_repo(repo)
    monkeypatch.setattr(template, "templates_dir", lambda: None)
    before = (repo.root / ".config/blueprint/base.just").read_text()
    done = run_cli(["apply", "--repo", str(repo.root), "--approve", "000000000000"], cwd=repo.root)
    assert done.returncode == 3
    assert "any-knowledge is missing from this environment" in done.stderr
    assert (repo.root / ".config/blueprint/base.just").read_text() == before


def test_the_digest_names_the_template_set_so_another_engine_environment_cannot_apply_the_plan(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """shelf-nbmm.191: the same repo gave digest ffbf in one environment and 5ec5 in another; now the difference is the template set."""
    _legacy_repo(repo)

    def digest() -> str:
        planned = status.judged(repo.root, repo.env, audit=False, concern=None)
        return status.build(repo.root, repo.env, planned.run, planned.fixable).digest

    first = digest()
    assert digest() == first
    other = tmp_path / "templates"
    shutil.copytree(template.require_templates(), other)
    (other / "another.md").write_text("another template set\n")
    monkeypatch.setattr(template, "templates_dir", lambda: other)
    assert digest() != first
