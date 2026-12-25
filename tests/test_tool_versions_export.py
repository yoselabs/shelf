"""The advertised tool versions blueprint ships are the shelf's own lock, exported: the committed file equals a fresh export."""

from __future__ import annotations

from pathlib import Path

from tools.tool_versions import tool_versions as export

_ROOT = Path(__file__).resolve().parent.parent


def test_the_committed_advertised_versions_equal_a_fresh_export_of_the_lock() -> None:
    committed = (_ROOT / export.OUTPUT).read_text(encoding="utf-8")
    assert committed == export.render(_ROOT / "uv.lock"), (
        "run `uv run python -I tools/tool_versions/tool_versions.py` and commit the result"
    )


def test_every_rostered_tool_is_in_the_lock() -> None:
    locked = export.locked_versions(_ROOT / "uv.lock")
    assert [name for name in export.roster() if name not in locked] == []


def test_the_roster_is_the_tools_the_profiles_install(tmp_path: Path) -> None:
    (tmp_path / "a.toml").write_text(
        'install = "uv add --dev Ruff; copy it"\ninstall2 = "`uv add --dev pytest pytest-cov`, then \'x\'"\n'
        'install3 = "uv add --dev \'import-linter>=2.17,<3\'; more"\ninstall4 = "uv add --dev ruff"\n',
        encoding="utf-8",
    )
    assert export.roster(tmp_path) == ("ruff", "pytest", "pytest-cov", "import-linter")


def test_a_tool_the_profiles_name_is_in_the_roster() -> None:
    assert {"ruff", "pyrefly", "pip-audit", "import-linter"} <= set(export.roster())
