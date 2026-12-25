"""The frozen findings (`.config/rule-floor.json`): what a repo already had when it took the floor, per (rule, file), and only falling.

The gate's own steps judge it; a warning a tool prints fails the step.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from blueprint import findings, floor
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.testing import run_cli

if TYPE_CHECKING:
    import subprocess

    from blueprint.testing import Repo

_PYPROJECT = (
    '[project]\nname = "c"\nversion = "0.1.0"\n\n[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
    '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
)
_CLEAN = "from __future__ import annotations\n\nimport sys\n\nsys.stdout.write('')\n".replace("'", '"')
_UNUSED = 'from __future__ import annotations\n\nimport os\nimport sys\n\nsys.stdout.write("")\n'
_TWICE = 'from __future__ import annotations\n\nimport os\nimport re\nimport sys\n\nsys.stdout.write("")\n'
_APP = "src/c/app.py"


def _based(repo: Repo, code: str, record: str | None = None) -> None:
    for name, text in floor.rendered().items():
        repo.write(name, text)
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("src/c/__init__.py", "")
    repo.write(_APP, code)
    if record is not None:
        repo.write(findings.RECORD, record)
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")


def _gate(repo: Repo, *args: str) -> subprocess.CompletedProcess[str]:
    return run_cli(["gate", *args, "--repo", str(repo.root)])


def _record(repo: Repo) -> dict[str, int]:
    return json.loads((repo.root / findings.RECORD).read_text())


def test_a_clean_repo_needs_no_record(repo: Repo) -> None:
    _based(repo, _CLEAN)
    result = _gate(repo, "lint")
    assert result.returncode == 0, result.stdout + result.stderr


def test_what_is_there_at_adoption_is_frozen_and_one_more_fails(repo: Repo) -> None:
    _based(repo, _UNUSED)
    assert _gate(repo, "lint").returncode == 1
    locked = _gate(repo, "baseline", "--lock")
    assert locked.returncode == 0, locked.stdout + locked.stderr
    assert _record(repo)[f"ruff:F401 {_APP}"] == 1
    assert _gate(repo, "lint").returncode == 0
    repo.write(_APP, _TWICE)
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "F401" in result.stdout
    assert _gate(repo, "baseline", "--lock").returncode == 1, "the record only shrinks"
    assert _record(repo)[f"ruff:F401 {_APP}"] == 1


def test_the_record_cannot_be_grown_by_hand_or_won_back_by_deleting_it(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _TWICE)
    repo.write(findings.RECORD, f'{{"ruff:F401 {_APP}": 2}}\n')
    assert _gate(repo, "lint").returncode == 1
    (repo.root / findings.RECORD).unlink()
    assert _gate(repo, "baseline", "--lock").returncode == 1


def test_a_fixed_finding_is_locked_lower(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _CLEAN)
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "baseline --lock" in result.stdout + result.stderr
    assert _gate(repo, "baseline", "--lock").returncode == 0
    assert not [k for k in _record(repo) if k.startswith("ruff:")]
    assert _gate(repo, "lint").returncode == 0


def test_type_findings_are_frozen_the_same_way(repo: Repo) -> None:
    _based(repo, _CLEAN + "\n\ndef f(a):\n    return a\n")
    assert _gate(repo, "typecheck", "--scope", "all").returncode == 1
    assert _gate(repo, "baseline", "--lock").returncode == 0
    assert any(k.startswith("pyrefly:implicit-any-parameter ") for k in _record(repo))
    assert _gate(repo, "typecheck", "--scope", "all").returncode == 0


def test_the_commit_hook_judges_staged_files_against_the_record(repo: Repo) -> None:
    _based(repo, _UNUSED, record=f'{{"ruff:F401 {_APP}": 1}}\n')
    repo.write(_APP, _UNUSED + "\n")
    repo.write(_APP, _UNUSED.replace('("")', '(" ")'))
    repo.git("add", _APP)
    result = _gate(repo, "hook")
    assert result.returncode == 0, result.stdout + result.stderr
    repo.write(_APP, _TWICE)
    repo.git("add", _APP)
    assert _gate(repo, "hook").returncode == 1


def test_a_warning_a_tool_prints_fails_the_step(repo: Repo) -> None:
    _based(repo, _CLEAN)
    base = repo.root / ".config/blueprint/ruff.base.toml"
    base.write_text(base.read_text().replace('"D203", ', ""))
    result = _gate(repo, "lint")
    assert result.returncode == 1
    assert "warning" in (result.stdout + result.stderr).lower()


def test_a_child_ignore_adds_to_the_parents(repo: Repo) -> None:
    """The defect of shelf-qoh5.11: ruff adds a child's `ignore` to its parent's; only `select` resets."""
    repo.write("base.toml", '[lint]\nselect = ["ALL"]\nignore = ["B"]\n')
    repo.write("pyproject.toml", '[tool.ruff]\nextend = "base.toml"\n[tool.ruff.lint]\nignore = ["E501"]\n')
    repo.write("a.py", "")
    repo.write("uv.lock", "")
    row = next(r for r in run(repo.root, env=repo.env).rows if r.id == "stack.python-uv.ruff-rules-kept")
    assert "B023" in row.evidence
    assert row.verdict is Verdict.FAILING


def test_a_repo_on_the_floor_passes_the_config_rows(repo: Repo) -> None:
    _based(repo, _CLEAN)
    repo.write("uv.lock", "")
    rows = {r.id: r for r in run(repo.root, env=repo.env).rows}
    for row in ("stack.python-uv.ruff-rules-kept", "stack.python-uv.pyrefly-errors"):
        assert rows[row].verdict is Verdict.PASSING, rows[row].evidence
    for role in ("linter", "types", "formatter"):
        row = rows[f"stack.python-uv.{role}"]
        assert "base.toml" not in row.evidence or row.verdict is Verdict.PASSING, row.evidence
