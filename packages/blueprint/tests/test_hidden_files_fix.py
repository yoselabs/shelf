"""`stack.hidden-files` has a fix `apply` performs (D2b): widen what Biome reads, drop a ruff exclude the defaults already serve."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from blueprint import apply, hidden_files

if TYPE_CHECKING:
    from blueprint.testing import Repo

_ROW = "stack.hidden-files"
_PYPROJECT = '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n'


def _ui(repo: Repo, biome: str) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", biome)
    for path in ("src/a.ts", "dev/server.mjs", "tests/a_checks.mjs"):
        repo.write(f"ui/{path}", "export {}\n")
    repo.commit()


def _apply(repo: Repo, *, yes: bool) -> apply.Result:
    return apply.apply(repo.root, _ROW, yes=yes, env=repo.env)


def test_biome_includes_gain_the_code_folders_it_did_not_reach(repo: Repo) -> None:
    _ui(repo, '{\n  "files": {\n    "includes": ["src/**", "!src/gen"]\n  }\n}\n')
    shown = _apply(repo, yes=False)
    assert "dev/**" in shown.diff
    assert "tests/**" in shown.diff
    assert "dev/**" not in (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert text.index('"dev/**"') < text.index('"!src/gen"')  # negations stay last: biome reads the list in order
    assert hidden_files.problems(repo.root, date(2026, 12, 20)) == []


def test_a_ruff_exclude_naming_a_node_folder_is_dropped_so_its_python_is_linted(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + '[tool.ruff]\nextend-exclude = ["../frontend", "gen", "node_modules"]\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("backend/gen/x.py", "")
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.declare_module("frontend")
    repo.commit()
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "backend/pyproject.toml").read_text(encoding="utf-8")
    assert "frontend" not in text
    assert "node_modules" not in text
    assert '"gen"' in text  # an exclusion with another purpose stays, for the owner to give a reason or close


def test_dropping_the_only_entry_of_a_replacing_exclude_removes_the_key_so_ruffs_defaults_stay(repo: Repo) -> None:
    repo.write("backend/pyproject.toml", _PYPROJECT + '[tool.ruff]\nexclude = ["../frontend"]\nline-length = 100\n')
    repo.write("backend/uv.lock", "version = 1\n")
    repo.write("backend/src/x/__init__.py", "")
    repo.write("frontend/package.json", "{}\n")
    repo.write("frontend/build_stamp.py", "")
    repo.declare_module("frontend")
    repo.commit()
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "backend/pyproject.toml").read_text(encoding="utf-8")
    assert "exclude" not in text
    assert "line-length = 100" in text


def test_a_hidden_folder_the_fix_has_no_rule_for_is_left_alone(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT + '[tool.ruff]\nextend-exclude = ["gen"]\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/x/__init__.py", "")
    repo.write("gen/x.py", "")
    repo.commit()
    assert _apply(repo, yes=True).applied is False


def test_a_long_includes_array_is_written_the_way_biome_formats_it(repo: Repo) -> None:
    """ogy run 6 D4: the fix wrote one long line and the repo's own `biome ci` rejected it (it breaks an array past 80 columns)."""
    long = '["src/**", "!src/generated/api", "!src/generated/schemas", "!src/vendor/legacy"]'
    _ui(repo, f'{{\n  "files": {{\n    "includes": {long}\n  }}\n}}\n')
    assert _apply(repo, yes=True).applied is True
    text = (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8")
    assert max(len(line) for line in text.splitlines()) <= 80
    assert text == (
        '{\n  "files": {\n    "includes": [\n      "dev/**",\n      "tests/**",\n      "src/**",\n'
        '      "!src/generated/api",\n      "!src/generated/schemas",\n      "!src/vendor/legacy"\n    ]\n  }\n}\n'
    )
