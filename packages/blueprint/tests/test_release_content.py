"""The `release.content` row: an artifact the repo ships holds no dev tooling and nothing it denies (shelf-nbmm.67)."""

from __future__ import annotations

import zipfile
from datetime import date
from typing import TYPE_CHECKING

from blueprint.model import FixedBy, Verdict
from blueprint.runner import run

if TYPE_CHECKING:
    from blueprint.testing import Repo

ROW = "release.content"


def _row(repo: Repo):
    rows = {r.id: r for r in run(repo.root, concern="release", env=repo.env, today=date(2026, 12, 1)).rows}
    return rows.get(ROW)


def _declare(repo: Repo, extra: str = "") -> None:
    repo.write(".config/blueprint.toml", f'[[release]]\nartifact = "dist/pack.zip"\nbuild = "just build"\n{extra}')


def _zip(repo: Repo, *names: str) -> None:
    (repo.root / "dist").mkdir(exist_ok=True)
    with zipfile.ZipFile(repo.root / "dist/pack.zip", "w") as zf:
        for name in names:
            zf.writestr(name, "x")


def test_a_repo_with_no_release_is_not_asked(repo: Repo) -> None:
    row = _row(repo)
    assert row is None or row.verdict is Verdict.NOT_APPLICABLE


def test_a_zip_that_ships_tests_and_the_build_script_fails_naming_them(repo: Repo) -> None:
    """2026-12-15: `build_zip.py` and the whole `tests/` folder shipped to a client with every gate green."""
    _declare(repo)
    _zip(repo, "app/main.py", "build_zip.py", "tests/test_a.py", "README.md")
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert row.fixed_by is FixedBy.OWNER
    assert "build_zip.py" in row.evidence
    assert "tests/test_a.py" in row.evidence
    assert "app/main.py" not in row.evidence


def test_a_clean_zip_passes(repo: Repo) -> None:
    _declare(repo)
    _zip(repo, "app/main.py", "README.md")
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.PASSING


def test_a_declared_deny_fails_and_an_allow_excuses_a_default(repo: Repo) -> None:
    _declare(repo, 'deny = ["config.toml"]\nallow = ["tests/fixtures/*"]\n')
    _zip(repo, "app/config.toml", "tests/fixtures/a.json")
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "app/config.toml" in row.evidence
    assert "fixtures" not in row.evidence


def test_a_folder_artifact_is_judged_like_a_zip(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[release]]\nartifact = "dist/pack"\n')
    repo.write("dist/pack/app/main.py", "x")
    repo.write("dist/pack/__pycache__/main.pyc", "x")
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.FAILING
    assert "__pycache__" in row.evidence


def test_an_artifact_not_built_is_not_checked_and_names_the_build(repo: Repo) -> None:
    _declare(repo)
    row = _row(repo)
    assert row is not None
    assert row.verdict is Verdict.NOT_CHECKED
    assert "just build" in row.remediation
