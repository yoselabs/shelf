"""The `stack.python-uv.locked-parity` row: a locked tool version is no lower than the advertised one, or the row names the exact remedy."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint import runner
from blueprint.concerns.uv import locked_parity
from blueprint.model import Verdict

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.runner import Row
    from blueprint.testing import Repo

_ROW = "stack.python-uv.locked-parity"


@pytest.fixture(autouse=True)
def advertised(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    file = tmp_path / "advertised.toml"
    file.write_text('[[tool]]\nname = "ruff"\nversion = "0.17.6"\n[[tool]]\nname = "pyrefly"\nversion = "1.5.2"\n', encoding="utf-8")
    monkeypatch.setattr(locked_parity, "_ADVERTISED", file)


def _row(repo: Repo, locked: dict[str, str], overrides: str = "") -> Row:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "".join(f'[[package]]\nname = "{n}"\nversion = "{v}"\n\n' for n, v in locked.items()))
    if overrides:
        repo.write(".config/blueprint.toml", overrides)
    repo.commit()
    return next(r for r in runner.run(repo.root, concern="stack", env=repo.env).rows if r.id == _ROW)


def test_matching_versions_pass(repo: Repo) -> None:
    assert _row(repo, {"ruff": "0.17.6", "pyrefly": "1.5.2", "other": "1"}).verdict is Verdict.PASSING


def test_a_version_ahead_of_the_advertised_one_passes(repo: Repo) -> None:
    assert _row(repo, {"ruff": "0.18.0", "pyrefly": "1.10.0"}).verdict is Verdict.PASSING


def test_numeric_segments_compare_as_numbers_not_text(repo: Repo) -> None:
    assert _row(repo, {"ruff": "0.17.10", "pyrefly": "1.5.2"}).verdict is Verdict.PASSING
    assert _row(repo, {"ruff": "0.9.9", "pyrefly": "1.5.2"}).verdict is Verdict.FAILING


def test_a_lower_version_fails_with_the_exact_remedy(repo: Repo) -> None:
    row = _row(repo, {"ruff": "0.16.0", "pyrefly": "1.5.2"})
    assert row.verdict is Verdict.FAILING
    assert "ruff 0.16.0 (advertised 0.17.6)" in row.evidence
    assert "uv add --dev ruff==0.17.6" in row.remediation
    assert "pyrefly==" not in row.remediation


def test_a_lock_without_advertised_tools_does_not_apply(repo: Repo) -> None:
    assert _row(repo, {"other": "1"}).verdict is Verdict.NOT_APPLICABLE


def test_a_dated_override_scoped_to_the_tool_excuses_it(repo: Repo) -> None:
    row = _row(
        repo,
        {"ruff": "0.16.0", "pyrefly": "1.5.2"},
        '[[override]]\nid = "stack.python-uv.locked-parity"\nscope = "ruff"\ncode = "not-applicable"\n'
        'reason = "upgrade is blocked"\nexpires = 2099-01-01\n',
    )
    assert row.verdict is Verdict.PASSING
    assert "excused: ruff" in row.evidence
