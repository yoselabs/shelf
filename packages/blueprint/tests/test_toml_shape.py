from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from blueprint import gate_py, init, pyproject_shape
from blueprint.config import SettingsConfig
from blueprint.toml_shape import BOOL, INT, STR, Table, TomlShapeError, Union, walk

if TYPE_CHECKING:
    from pathlib import Path

    from blueprint.testing import Repo

_ALL: list[tuple[str, object]] = [
    ("dependency-groups", {"dependency-groups": 1}),
    ("dependency-groups.k", {"dependency-groups": {"k": 1}}),
    ("dependency-groups.k[0]", {"dependency-groups": {"k": [1]}}),
    ("project", {"project": 1}),
    ("project.dependencies", {"project": {"dependencies": 1}}),
    ("project.dependencies[0]", {"project": {"dependencies": [1]}}),
    ("project.name", {"project": {"name": 1}}),
    ("project.optional-dependencies", {"project": {"optional-dependencies": 1}}),
    ("project.optional-dependencies.k", {"project": {"optional-dependencies": {"k": 1}}}),
    ("project.optional-dependencies.k[0]", {"project": {"optional-dependencies": {"k": [1]}}}),
    ("project.requires-python", {"project": {"requires-python": 1}}),
    ("project.scripts", {"project": {"scripts": 1}}),
    ("project.scripts.k", {"project": {"scripts": {"k": 1}}}),
    ("project.version", {"project": {"version": 1}}),
    ("tool", {"tool": 1}),
    ("tool.blueprint", {"tool": {"blueprint": 1}}),
    ("tool.pyrefly", {"tool": {"pyrefly": 1}}),
    ("tool.ruff", {"tool": {"ruff": 1}}),
    ("tool.shelf-size", {"tool": {"shelf-size": 1}}),
    ("tool.uv", {"tool": {"uv": 1}}),
    ("tool.uv.workspace", {"tool": {"uv": {"workspace": 1}}}),
]


@pytest.mark.parametrize(("path", "document"), _ALL, ids=[f"{p}={d}" for p, d in _ALL])
def test_a_wrong_type_at_any_declared_key_is_refused_at_its_path(path: str, document: object) -> None:
    with pytest.raises(TomlShapeError) as refused:
        walk(pyproject_shape.PYPROJECT, document, "pyproject.toml", "")
    assert refused.value.path == path
    assert str(refused.value).startswith(f"pyproject.toml: {path} must be ")


def test_an_absent_key_and_an_unknown_key_pass() -> None:
    assert pyproject_shape.parse("[tool.other]\nx = 1\n[project]\nfuture = [1]\n") == {
        "tool": {"other": {"x": 1}},
        "project": {"future": [1]},
    }


def test_a_bool_is_not_an_int_and_an_int_is_not_a_string() -> None:
    for shape, value in ((INT, True), (STR, 1), (BOOL, 1)):
        with pytest.raises(TomlShapeError, match="must be"):
            walk(shape, value, "f.toml", "k")


def test_a_union_names_every_option_it_refused() -> None:
    with pytest.raises(TomlShapeError, match="a string or a table, found an integer"):
        walk(Union((STR, Table())), 1, "f.toml", "k")


@pytest.mark.parametrize(
    ("text", "path"),
    [
        ("[tool]\nruff = []\n", "tool.ruff"),
        ("[tool]\npyrefly = 1\n", "tool.pyrefly"),
        ("[project]\ndependencies = 1\n", "project.dependencies"),
        ("[project]\noptional-dependencies = 1\n", "project.optional-dependencies"),
        ("[project.optional-dependencies]\nextra = 1\n", "project.optional-dependencies.extra"),
    ],
)
def test_the_known_malformed_spellings_are_refused_in_one_place(text: str, path: str) -> None:
    with pytest.raises(TomlShapeError) as refused:
        pyproject_shape.parse(text)
    assert refused.value.path == path


@pytest.mark.parametrize("tool", ["ruff = []", "pyrefly = 1", "uv = 1"])
def test_apply_refuses_a_malformed_pyproject_and_writes_nothing(repo: Repo, capsys: pytest.CaptureFixture[str], tool: str) -> None:
    text = f'[project]\nname = "app"\nversion = "0"\nrequires-python = ">=3.12"\n[tool]\n{tool}\n'
    repo.write("pyproject.toml", text)
    repo.write("uv.lock", "")
    assert init.write_plan(repo.root, repo.env, frozenset(), SettingsConfig(no_hooks=True)) == 2
    assert f"tool.{tool.split(' ', maxsplit=1)[0]} must be a table" in capsys.readouterr().err
    assert (repo.root / "pyproject.toml").read_text(encoding="utf-8") == text


def test_a_checkout_folder_named_with_a_trailing_space_is_still_the_git_top(
    tmp_path: Path, repo: Repo, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    top = tmp_path / "app "
    (top / "backend").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(top)], env=repo.env, check=True, capture_output=True)
    assert gate_py.anchor(top / "backend") == (top.resolve(), "backend/")
