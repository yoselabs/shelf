"""Which file ruff reads: `.ruff.toml`, else `ruff.toml`, else a pyproject with `[tool.ruff]`, and that one whole (probed against ruff's
`--show-settings`, 2026-12-17). Both blueprint readers of ruff's config ask `tools.ruff.resolve`, so they cannot disagree."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from blueprint.model import Verdict
from blueprint.runner import run
from blueprint.tools import At
from blueprint.tools.ruff import FILES, TOOL, in_folder, resolve
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from blueprint.testing import Repo


def _loader(files: dict[str, dict[str, object]]) -> Callable[[str], dict[str, object] | None]:
    return files.get


def test_the_dot_file_beats_ruff_toml_beats_a_pyproject() -> None:
    everything: dict[str, dict[str, object]] = {n: {"exclude": [n]} for n in FILES}
    everything["pyproject.toml"] = {"tool": {"ruff": {"exclude": ["pyproject.toml"]}}}
    assert resolve(_loader(everything)).source == ".ruff.toml"  # type: ignore[union-attr]
    del everything[".ruff.toml"]
    assert resolve(_loader(everything)).source == "ruff.toml"  # type: ignore[union-attr]
    del everything["ruff.toml"]
    found = resolve(_loader(everything))
    assert found is not None
    assert (found.source, found.settings) == ("pyproject.toml", {"exclude": ["pyproject.toml"]})


def test_a_pyproject_without_a_ruff_table_is_not_a_ruff_config() -> None:
    assert resolve(_loader({"pyproject.toml": {"project": {"name": "x"}}})) is None


def test_a_dot_file_with_no_lint_table_still_wins_over_a_pyproject_that_has_one() -> None:
    found = resolve(_loader({".ruff.toml": {"line-length": 100}, "pyproject.toml": {"tool": {"ruff": {"lint": {"select": ["S"]}}}}}))
    assert found is not None
    assert found.source == ".ruff.toml"
    assert "lint" not in found.settings


def test_no_config_resolves_to_nothing() -> None:
    assert resolve(_loader({})) is None


def test_hidden_reads_the_one_file_ruff_reads_not_a_merge(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('exclude = ["from_ruff_toml"]\n', encoding="utf-8")
    pyproject: dict[str, object] = {"ruff": {"exclude": ["from_pyproject"]}}
    subjects = [h.subject for h in TOOL.hidden(At(tmp_path, ".", pyproject))]
    assert subjects == ["from_ruff_toml"]


@pytest.mark.parametrize("layout", ["dot-file-without-exclude", "ruff-toml-without-exclude"])
def test_lint_paths_reads_the_resolved_file_not_the_first_that_sets_an_exclude(repo: Repo, layout: str) -> None:
    """A higher file with no `exclude` means ruff excludes nothing from the pyproject: `gen` stays linted."""
    repo.write("pyproject.toml", '[project]\nname = "x"\n[tool.ruff]\nexclude = ["gen"]\n[tool.blueprint.gate]\nlint-paths = ["src"]\n')
    repo.write(".ruff.toml" if layout.startswith("dot") else "ruff.toml", "line-length = 100\n")
    repo.write("src/m.py", "x = 1\n")
    repo.write("gen/g.py", "x = 1\n")
    repo.commit()
    row = {r.id: r for r in run(repo.root, concern="gate", env=repo.env).rows}["gate.lint-paths-cover-python"]
    assert row.verdict is Verdict.FAILING


@given(command=st.text(), folder=st.text(min_size=1).filter(lambda f: f != "."))
def test_a_command_for_a_folder_below_the_root_starts_with_a_cd_and_at_the_root_is_left_alone(command: str, folder: str) -> None:
    assert in_folder(".", command) == command
    moved = in_folder(folder, command)
    assert moved.startswith("cd ")
    assert moved.endswith(f" && {command}")
