from __future__ import annotations

import json
import re
import tomllib
from datetime import date
from typing import TYPE_CHECKING

import pytest
from blueprint import floor
from blueprint.config_at import read_jsonc
from blueprint.floor import replaced
from hypothesis import given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from blueprint.testing import Repo

_TODAY = date(2026, 12, 25)


_MANIFEST = """[project]
name = "c"
version = "0.1.0"

[tool.ruff]
extend = ".config/blueprint/ruff.base.toml"
extend-exclude = ["vendored"]
format.exclude = ["*.md"]

[tool.ruff.lint]
preview = true
select = [
    "E",
    "PLW1514",
    "XYZ999",
]
ignore = ["E501"]
extend-select = ["E999"]

[tool.ruff.lint.mccabe]
max-complexity = 20

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"os.system".msg = "use subprocess.run"

[tool.pyrefly]
extends = ".config/blueprint/pyrefly.base.toml"
preset = "strict"
project-excludes = [
    "vendored/**",
]

[[tool.pyrefly.sub-config]]
matches = "tests/**"

[[tool.pyrefly.sub-config]]
matches = "more/**"

[tool.shelf-preset]
ruff-select-omitted = []

[tool.other]
kept = true
"""


def _bases(repo: Repo, manifest: str) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", manifest)
    repo.write("src/c/__init__.py", "")


def test_the_settings_the_floor_replaces_go_and_what_only_adds_rules_stays(repo: Repo) -> None:
    _bases(repo, _MANIFEST)
    assert replaced.drop(repo.root, _TODAY) == ["pyproject.toml"]
    data = tomllib.loads((repo.root / "pyproject.toml").read_text(encoding="utf-8"))
    ruff = data["tool"]["ruff"]
    assert set(ruff) == {"extend", "lint"}
    assert ruff["lint"]["extend-select"] == ["E999", "XYZ999"]
    assert "select" not in ruff["lint"]
    assert "ignore" not in ruff["lint"]
    assert "preview" not in ruff["lint"]
    assert ruff["lint"].get("mccabe", {}) == {}
    assert ruff["lint"]["flake8-tidy-imports"]["banned-api"]["os.system"]["msg"] == "use subprocess.run"
    assert set(data["tool"]["pyrefly"]) == {"extends"}
    assert "shelf-preset" not in data["tool"]
    assert data["tool"]["other"] == {"kept": True}
    assert floor.problems(repo.root, _TODAY) == []


def test_a_biome_setting_below_the_floor_goes_and_the_rest_of_the_file_stays_as_written(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write(
        "biome.jsonc",
        """{
  "extends": ["./.config/blueprint/biome.base.json"],
  // keep me
  "linter": {
    "rules": {
      "recommended": true,
      "security": { "noDangerouslySetInnerHtml": "off" }
    }
  },
  "overrides": [
    {
      "includes": ["a/*.js"],
      "formatter": { "enabled": false },
      "linter": { "rules": { "style": { "useImportType": "off" } } }
    }
  ]
}
""",
    )
    repo.write("a/x.js", "export const x = 1;\n")
    assert replaced.drop(repo.root, _TODAY) == ["biome.jsonc"]
    assert "// keep me" in (repo.root / "biome.jsonc").read_text(encoding="utf-8")
    config = read_jsonc(repo.root / "biome.jsonc")
    assert config["linter"] == {"rules": {"security": {}}}
    assert config["overrides"] == [{"includes": ["a/*.js"], "formatter": {}, "linter": {"rules": {"style": {}}}}]
    assert floor.problems(repo.root, _TODAY) == []


@pytest.mark.parametrize(
    ("text", "paths", "left"),
    [
        ('{"a": 1, "b": 2}', ["a"], {"b": 2}),
        ('{"a": 1, "b": 2}', ["b"], {"a": 1}),
        ('{"a": {"b": [1, {"c": "}"}]}}', ["a.b"], {"a": {}}),
        ('{"a": [{"b": 1, "c": 2}, {"b": 3}]}', ["a.b"], {"a": [{"c": 2}, {}]}),
        ('{\n  "a": 1, // why\n  "b": 2\n}\n', ["a"], {"b": 2}),
    ],
)
def test_a_json_member_is_cut_out_with_its_comma(text: str, paths: list[str], left: object) -> None:
    out = replaced.json_without(text, paths)
    assert json.loads(re.sub(r"//[^\n]*", "", out)) == left


@given(
    st.dictionaries(st.text(st.characters(codec="ascii", categories=["L"]), min_size=1, max_size=4), st.integers(), max_size=5), st.data()
)
def test_json_without_leaves_exactly_the_other_members(held: dict[str, int], data: st.DataObject) -> None:
    cut = data.draw(st.lists(st.sampled_from(sorted(held)), unique=True) if held else st.just(list[str]()))
    left = json.loads(replaced.json_without(json.dumps(held, indent=2), cut))
    assert left == {k: v for k, v in held.items() if k not in cut}
