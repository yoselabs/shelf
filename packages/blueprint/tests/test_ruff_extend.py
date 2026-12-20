"""ruff's `extend` chain and nested configs, as `ruff check --show-settings` merges them (probed 2026-12-17):

- a plain list or map (`exclude`, `lint.exclude`, `format.exclude`, `per-file-ignores`): the child replaces the parent's, or inherits it
  when it sets none;
- `extend-exclude` and `extend-per-file-ignores`: parent's and child's both stay;
- a pattern is read from the folder of the config that wrote it, so the parent's patterns are not the child's folder.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from blueprint import hidden_files
from blueprint.tools import At
from blueprint.tools.ruff import TOOL

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_PARENT = """exclude = ["p_ex"]
extend-exclude = ["p_ext"]
[lint]
exclude = ["pl_ex"]
[lint.per-file-ignores]
"p_pfi/*" = ["ALL"]
[lint.extend-per-file-ignores]
"pe_pfi/*" = ["ALL"]
[format]
exclude = ["pf_ex"]
"""


def _subjects(root: Path, folder: str) -> set[str]:
    return {h.subject for h in TOOL.hidden(At(root, folder, {}))}


def _write(root: Path, rel: str, text: str) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


def test_a_child_replaces_exclude_and_per_file_ignores_but_keeps_the_parents_extend_lists(tmp_path: Path) -> None:
    _write(tmp_path, "ruff.toml", _PARENT)
    _write(
        tmp_path,
        "pkg/ruff.toml",
        'extend = "../ruff.toml"\nexclude = ["c_ex"]\nextend-exclude = ["c_ext"]\n'
        '[lint.per-file-ignores]\n"c_pfi/*" = ["ALL"]\n[lint.extend-per-file-ignores]\n"c_epfi/*" = ["ALL"]\n',
    )
    assert _subjects(tmp_path, "pkg") == {
        "pkg/c_ex",  # replaces the parent's `exclude`
        "p_ext",  # the parent's extend-exclude stays, and is read from the parent's folder
        "pkg/c_ext",
        "pl_ex",  # lint.exclude and format.exclude are inherited, from the parent's folder
        "pf_ex",
        "pkg/c_pfi/*",  # replaces the parent's per-file-ignores
        "pe_pfi/*",  # the parent's extend-per-file-ignores stays
        "pkg/c_epfi/*",
    }


def test_a_child_that_sets_lint_exclude_replaces_the_parents(tmp_path: Path) -> None:
    _write(tmp_path, "ruff.toml", _PARENT)
    _write(tmp_path, "pkg/ruff.toml", 'extend = "../ruff.toml"\n[lint]\nexclude = ["cl_ex"]\n')
    found = _subjects(tmp_path, "pkg")
    assert "pkg/cl_ex" in found
    assert "pl_ex" not in found


def test_a_pyproject_can_extend_a_ruff_toml_and_the_other_way_round(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", '[tool.ruff]\nextend-exclude = ["from_root_pyproject"]\n')
    _write(tmp_path, "pkg/ruff.toml", 'extend = "../pyproject.toml"\nextend-exclude = ["from_child"]\n')
    assert _subjects(tmp_path, "pkg") == {"from_root_pyproject", "pkg/from_child"}


def test_an_extend_loop_ends(tmp_path: Path) -> None:
    _write(tmp_path, "a/ruff.toml", 'extend = "../b/ruff.toml"\nexclude = ["in_a"]\n')
    _write(tmp_path, "b/ruff.toml", 'extend = "../a/ruff.toml"\nexclude = ["in_b"]\n')
    assert _subjects(tmp_path, "a") == {"a/in_a"}


def test_an_extend_to_a_missing_file_is_just_the_config_itself(tmp_path: Path) -> None:
    _write(tmp_path, "ruff.toml", 'extend = "nowhere.toml"\nexclude = ["gen"]\n')
    assert _subjects(tmp_path, ".") == {"gen"}


def test_a_nested_package_config_that_hides_files_is_listed(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "x"\nversion = "0"\nrequires-python = ">=3.12"\n')
    repo.write("uv.lock", "version = 1\n")
    repo.write("src/x/__init__.py", "")
    repo.write("packages/a/pyproject.toml", '[tool.ruff]\nextend = "../../pyproject.toml"\nextend-exclude = ["generated"]\n')
    repo.write("packages/b/ruff.toml", '[lint.per-file-ignores]\n"vendored/*" = ["ALL"]\n')
    repo.write("packages/c/pyproject.toml", '[project]\nname = "c"\n[tool.pytest.ini_options]\naddopts = "--exclude-x"\n')
    repo.write("packages/a/generated/g.py", "")  # an exclusion is listed only when it hides a tracked file (D2c)
    repo.write("packages/b/vendored/v.py", "")
    repo.commit()
    subjects = {h.subject for h in hidden_files.found(repo.root)}
    assert {"packages/a/generated", "packages/b/vendored/*"} <= subjects
    assert not any(s.startswith("packages/c") for s in subjects)
