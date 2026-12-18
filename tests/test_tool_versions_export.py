"""The advertised tool versions blueprint ships are the shelf's own lock, exported: the committed file equals a fresh export."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "tools" / "tool_versions" / "tool_versions.py"


def _load():
    spec = importlib.util.spec_from_file_location("tool_versions_export", _SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_committed_advertised_versions_equal_a_fresh_export_of_the_lock() -> None:
    export = _load()
    committed = (_ROOT / export.OUTPUT).read_text(encoding="utf-8")
    assert committed == export.render(_ROOT / "uv.lock"), (
        "run `uv run python -I tools/tool_versions/tool_versions.py` and commit the result"
    )


def test_every_rostered_tool_is_in_the_lock() -> None:
    export = _load()
    locked = export.locked_versions(_ROOT / "uv.lock")
    assert [name for name in export.roster() if name not in locked] == []


def test_the_roster_is_the_tools_the_profiles_install(tmp_path: Path) -> None:
    export = _load()
    (tmp_path / "a.toml").write_text(
        'install = "uv add --dev Ruff; copy it"\ninstall2 = "`uv add --dev pytest pytest-cov`, then \'x\'"\n'
        'install3 = "uv add --dev \'import-linter>=2.17,<3\'; more"\ninstall4 = "uv add --dev ruff"\n',
        encoding="utf-8",
    )
    assert export.roster(tmp_path) == ("ruff", "pytest", "pytest-cov", "import-linter")


def test_a_tool_the_profiles_name_is_in_the_roster() -> None:
    export = _load()
    assert {"ruff", "pyrefly", "pip-audit", "import-linter"} <= set(export.roster())
