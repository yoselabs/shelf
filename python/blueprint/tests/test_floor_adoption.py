from __future__ import annotations

import json
import re
import subprocess
import tomllib
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from blueprint.concerns.stacks.profile_data import load_profiles
from blueprint.concerns.stacks.stack import judge_role
from blueprint.config_at import read_jsonc
from blueprint.floor import adopt, replaced
from blueprint.model import Context
from blueprint.profile import detect, load_state
from blueprint.stacks.node import node_lint
from hypothesis import given
from hypothesis import strategies as st
from python.blueprint.tests.test_rule_floor import js_consumer, real_biome
from stream_proc.testing import popen_from_run

from blueprint import adoption_moves, code_files, comment_ban, comment_sources, findings, floor, floor_adoption, floor_pins, shelf_sources

if TYPE_CHECKING:
    from blueprint.testing import Repo

FLOOR_TODAY = date(2026, 12, 25)
_SHELF = Path(__file__).resolve().parents[3]
_RUFF = '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n'
_PYREFLY = '[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n'
_PROJECT = '[project]\nname = "c"\nversion = "0.1.0"\n\n'


def _consumer(repo: Repo, extra: str = "", *, ruff: str = _RUFF, pyrefly: str = _PYREFLY) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("pyproject.toml", _PROJECT + ruff + pyrefly + extra)
    repo.write("src/c/__init__.py", "")


def floor_problems(repo: Repo) -> str:
    return "\n".join(floor.problems(repo.root, FLOOR_TODAY))


def approve_floor(repo: Repo, rule: str, file: str) -> None:
    repo.write(
        ".config/blueprint.toml",
        f'[[approval]]\nrule = "{rule}"\nfile = "{file}"\nreason = "why"\ndecided_by = "owner"\nconfirmed_on = 2026-12-25\n',
    )


def _adopted(repo: Repo) -> list[str]:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    written = adopt.write(repo.root, FLOOR_TODAY)
    assert adopt.write(repo.root, FLOOR_TODAY) == [], "a second run writes nothing"
    return written


def _text(repo: Repo, rel: str) -> str:
    return (repo.root / rel).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("before", "kept"),
    [
        (_PROJECT, ""),
        (_PROJECT + "\n[tool.ruff]\nline-length = 100  # ours\n", "line-length = 100  # ours"),
        (_PROJECT + '\n[tool.ruff.lint]\nextend-select = ["E501"]\n', 'extend-select = ["E501"]'),
        (_PROJECT + '\n[tool.pyrefly.errors]\nexplicit-any = "error"\n', 'explicit-any = "error"'),
    ],
)
def test_the_python_manifest_gets_both_lines_and_keeps_its_own(repo: Repo, before: str, kept: str) -> None:
    repo.write("backend/pyproject.toml", before)
    repo.write("backend/a.py", "")
    sample = "backend/evals/x/fixtures/pyproject.toml"
    repo.write(sample, before)
    assert _adopted(repo) == ["backend/pyproject.toml"]
    assert (repo.root / sample).read_bytes() == before.encode()
    after = _text(repo, "backend/pyproject.toml")
    tool = tomllib.loads(after)["tool"]
    assert tool["ruff"]["extend"] == "../.config/blueprint/ruff.base.toml"
    assert tool["pyrefly"]["extends"] == "../.config/blueprint/pyrefly.base.toml"
    assert kept in after
    assert floor.problems(repo.root, FLOOR_TODAY) == []


def test_a_plain_ruff_file_and_a_chain_are_extended_at_the_end(repo: Repo) -> None:
    repo.write("pyproject.toml", _PROJECT + '\n[tool.ruff]\n[tool.pyrefly]\nextends = ".config/blueprint/pyrefly.base.toml"\n')
    repo.write("demo/ruff.toml", '# ours\nextend = "../pyproject.toml"\n')
    repo.write("tools/ruff.toml", '[lint]\nextend-select = ["E501"]\n')
    repo.write("demo/a.py", "")
    repo.write("tools/b.py", "")
    assert _adopted(repo) == ["pyproject.toml", "tools/ruff.toml"]
    assert _text(repo, "demo/ruff.toml") == '# ours\nextend = "../pyproject.toml"\n'
    assert tomllib.loads(_text(repo, "tools/ruff.toml"))["extend"] == "../.config/blueprint/ruff.base.toml"
    assert floor.problems(repo.root, FLOOR_TODAY) == []


@pytest.mark.parametrize(
    ("before", "chain"),
    [
        ('{\n  // ours\n  "linter": { "enabled": true }\n}\n', ["../.config/blueprint/biome.base.json"]),
        ("{}\n", ["../.config/blueprint/biome.base.json"]),
        ('{ "extends": "./mine.json" }\n', ["../.config/blueprint/biome.base.json", "./mine.json"]),
        ('{\n  "extends": [\n    "./mine.json"\n  ]\n}\n', ["../.config/blueprint/biome.base.json", "./mine.json"]),
        ('{ "extends": [] }\n', ["../.config/blueprint/biome.base.json"]),
    ],
)
def test_biome_gets_the_base_before_its_own_configs(repo: Repo, before: str, chain: list[str]) -> None:
    repo.write("ui/biome.jsonc", before)
    repo.write("ui/mine.json", "{}\n")
    repo.write("ui/a.ts", "export {};\n")
    assert "ui/biome.jsonc" in _adopted(repo)
    assert read_jsonc(repo.root / "ui/biome.jsonc")["extends"] == chain
    assert ("// ours" in before) == ("// ours" in _text(repo, "ui/biome.jsonc"))
    assert floor.problems(repo.root, FLOOR_TODAY) == []


@pytest.mark.parametrize(
    ("before", "chain"),
    [
        ('{\n  "compilerOptions": { "strict": true }, // ours\n  "include": ["src"]\n}\n', "../.config/blueprint/tsconfig.base.json"),
        ('{ "extends": "./mine.json", "include": ["src"] }\n', ["../.config/blueprint/tsconfig.base.json", "./mine.json"]),
    ],
)
def test_tsconfig_gets_the_base(repo: Repo, before: str, chain: object) -> None:
    repo.write("ui/tsconfig.json", before)
    repo.write("ui/mine.json", "{}\n")
    repo.write("ui/biome.json", '{ "extends": ["../.config/blueprint/biome.base.json"] }\n')
    repo.write("ui/src/a.ts", "export {};\n")
    assert _adopted(repo) == ["ui/tsconfig.json"]
    assert read_jsonc(repo.root / "ui/tsconfig.json")["extends"] == chain
    assert floor.problems(repo.root, FLOOR_TODAY) == []


def test_a_config_that_already_reaches_the_floor_is_left_alone(repo: Repo) -> None:
    repo.write("ui/biome.json", '{ "extends": ["./near.json"] }\n')
    repo.write("ui/near.json", '{ "extends": ["../.config/blueprint/biome.base.json"] }\n')
    repo.write("ui/a.ts", "export {};\n")
    assert _adopted(repo) == []


_SHAPES = [
    ("biome", "linter", {"ui/biome.json": '{"extends": ["../.config/blueprint/biome.base.json"]}'}, True),
    (
        "biome",
        "linter",
        {"ui/biome.json": '{"extends": "./near.json"}', "ui/near.json": '{"extends": ["../.config/blueprint/biome.base.json"]}'},
        True,
    ),
    ("biome", "linter", {"ui/biome.json": '{"extends": "//"}', "biome.json": '{"extends": [".config/blueprint/biome.base.json"]}'}, True),
    ("biome", "linter", {"ui/biome.jsonc": "{}"}, False),
    ("biome", "linter", {"ui/biome.json": '{"extends": ["./near.json"]}', "ui/near.json": "{}"}, False),
    ("tsconfig", "types", {"ui/tsconfig.json": '{"extends": "../.config/blueprint/tsconfig.base.json"}'}, True),
    (
        "tsconfig",
        "types",
        {"ui/tsconfig.json": '{"extends": "./near"}', "ui/near.json": '{"extends": "../.config/blueprint/tsconfig.base.json"}'},
        True,
    ),
    ("tsconfig", "types", {"ui/tsconfig.json": '{"extends": "./near.json"}', "ui/near.json": "{}"}, False),
]


@pytest.mark.parametrize(("tool", "role", "files", "reached"), _SHAPES)
def test_a_profile_row_and_the_floor_check_read_the_same_chain(
    repo: Repo, tool: str, role: str, files: dict[str, str], *, reached: bool
) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("ui/package.json", '{"name":"ui"}')
    repo.write("ui/a.ts", "export {};\n")
    for path, text in files.items():
        repo.write(path, text)
    refused = [p for p in floor.problems(repo.root, FLOOR_TODAY) if p.startswith(f"ui/{tool}.") and "does not reach" in p]
    assert (not refused) is reached
    ctx = Context(repo=repo.root, profile=detect(repo.root, load_state(repo.root)), env=dict(repo.env))
    judged = judge_role(ctx, "node", load_profiles()["node"], role, "biome ci tsc", root="ui")
    assert (judged.verdict != "not-set-up") is reached, judged.evidence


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
    assert replaced.drop(repo.root, FLOOR_TODAY) == ["pyproject.toml"]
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
    assert floor.problems(repo.root, FLOOR_TODAY) == []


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
    assert replaced.drop(repo.root, FLOOR_TODAY) == ["biome.jsonc"]
    assert "// keep me" in (repo.root / "biome.jsonc").read_text(encoding="utf-8")
    config = read_jsonc(repo.root / "biome.jsonc")
    assert config["linter"] == {"rules": {"security": {}}}
    assert config["overrides"] == [{"includes": ["a/*.js"], "formatter": {}, "linter": {"rules": {"style": {}}}}]
    assert floor.problems(repo.root, FLOOR_TODAY) == []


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


_ADOPTING = (
    '[tool.ruff]\nextend = ".config/blueprint/ruff.base.toml"\n\n[tool.ruff.lint]\nignore = ["T201"]\n'
    '\n[tool.ruff.lint.per-file-ignores]\n"tools/*.py" = ["T201"]\n\n'
)


def test_replaced_settings_preserve_fixture_manifests(repo: Repo) -> None:
    before = '[tool.shelf-preset]\nversion = "old"\n'
    samples = ["evals/x/fixtures/pyproject.toml", "tests/fixtures/pyproject.toml"]
    repo.write("pyproject.toml", '[project]\nname = "app"\n' + before)
    for path in samples:
        repo.write(path, before)
    replaced.drop(repo.root, FLOOR_TODAY)
    for path in samples:
        assert (repo.root / path).read_bytes() == before.encode()
    assert "shelf-preset" not in (repo.root / "pyproject.toml").read_text()


_OLD_PIN = (
    '[tool.uv.sources]\nblueprint = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/blueprint", '
    'tag = "blueprint-v0.1.0" }\n\n'
)
_UNTIDY = "from __future__ import annotations\n\nimport sys\nimport os\n\n# why\nprint(sys.argv)\nexcept_me = 1\n"


def test_the_first_adoption_cuts_replaced_settings_strips_comments_fixes_what_is_safe_and_freezes_the_rest(
    repo: Repo, capsys: pytest.CaptureFixture[str]
) -> None:
    _consumer(repo, pyrefly=_PYREFLY)
    repo.write("pyproject.toml", _PROJECT + _OLD_PIN + _ADOPTING + _PYREFLY)
    repo.write("src/c/app.py", _UNTIDY)
    repo.write("tools/run.py", "import os\n\nprint(os.name)\n")
    repo.commit()
    repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
    repo.git("checkout", "-q", "-b", "work")
    assert floor_adoption.due(repo.root, FLOOR_TODAY)
    said = floor_adoption.run(repo.root, FLOOR_TODAY, repo.env)
    assert said.error == ""
    progress = capsys.readouterr().err
    assert "adopt: extend configs ..." in progress
    assert "adopt: freeze findings ..." in progress
    text = (repo.root / "src/c/app.py").read_text(encoding="utf-8")
    assert "# why" not in text
    assert "import os" not in text
    assert 'ignore = ["T201"]' not in (repo.root / "pyproject.toml").read_text(encoding="utf-8")
    assert "ruff:T201" in (repo.root / findings.RECORD).read_text(encoding="utf-8")
    assert floor.problems(repo.root, FLOOR_TODAY) == []
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


def test_a_repo_already_on_this_blueprint_is_not_adopted_again_by_apply(repo: Repo) -> None:
    _consumer(repo, _OLD_PIN.replace("blueprint-v0.1.0", shelf_sources.snapshot_tag()))
    repo.write("src/c/app.py", "# why\nx = 1\n")
    repo.commit()
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


def test_code_no_ruff_config_covers_gets_a_root_one_that_only_extends_the_floor(repo: Repo) -> None:
    for name, text in floor.bases().items():
        repo.write(f".config/blueprint/{name}", text)
    repo.write("backend/pyproject.toml", _PROJECT + '[tool.ruff]\nextend = "../.config/blueprint/ruff.base.toml"\n')
    repo.write("tools/loose.py", "x = 1\n")
    assert floor_adoption.root_ruff(repo.root, FLOOR_TODAY) == ["ruff.toml"]
    assert (repo.root / "ruff.toml").read_text(encoding="utf-8") == 'extend = ".config/blueprint/ruff.base.toml"\n'
    assert floor_adoption.root_ruff(repo.root, FLOOR_TODAY) == []


def test_a_repo_with_nothing_to_adopt_is_left_alone(repo: Repo) -> None:
    _consumer(repo)
    repo.commit()
    assert not floor_adoption.due(repo.root, FLOOR_TODAY)


_MISE = """[tools]
"github:biomejs/biome" = { version = "2.6.8", bin = "biome" }
"""


def test_adoption_pins_the_missing_tools_and_moves_biome_to_the_floors_version(repo: Repo) -> None:
    repo.write(".config/mise.toml", _MISE)
    repo.write("hooks/run.sh", "#!/bin/sh\necho 1\n")
    repo.fake_tool(repo.bin_dir / "mise", '[{"version": "0.9.0"}, {"version": "0.12.0"}]')
    repo.commit()
    done = floor_pins.write(repo.root, repo.env)
    assert done.error == ""
    tools = tomllib.loads((repo.root / ".config/mise.toml").read_text(encoding="utf-8"))["tools"]
    assert tools["github:biomejs/biome"]["version"] == "2.6.11"
    assert tools["shellcheck"] == "0.12.0"


def test_biome_repinning_preserves_fixture_packages(repo: Repo) -> None:
    before = '{"devDependencies":{"@biomejs/biome":"2.6.8"}}\n'
    samples = ["evals/x/fixtures/package.json", "tests/fixtures/package.json"]
    for path in ["package.json", *samples]:
        repo.write(path, before)
    repo.fake_tool(repo.bin_dir / "pnpm", "")
    assert floor_pins.write(repo.root, repo.env).error == ""
    for path in samples:
        assert (repo.root / path).read_bytes() == before.encode()
    assert (repo.root / "package.json").read_bytes() != before.encode()


def test_adoption_declares_a_module_for_code_no_module_holds(repo: Repo) -> None:
    repo.write(".config/blueprint.toml", '[[module]]\npath = "backend"\nstack = "python"\n')
    repo.write("backend/a.py", "x = 1\n")
    repo.write("backend/gates/read.js", "export const x = 1;\n")
    repo.write("hooks/run", "#!/bin/sh\necho 1\n")
    repo.commit()
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == [".config/blueprint.toml"]
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [(m["path"], m["stack"]) for m in held] == [("backend", "python"), ("backend/gates", "node"), ("hooks", "shell")]
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == []


def test_adoption_declares_only_the_topmost_folder_and_never_two_modules_of_one_name(repo: Repo) -> None:
    repo.write("labs/one/build.js", "export const a = 1;\n")
    repo.write("labs/one/qa/check.js", "export const b = 1;\n")
    repo.write("x/qa/c.js", "export const c = 1;\n")
    repo.write("y/qa/d.js", "export const d = 1;\n")
    repo.commit()
    floor_adoption.declare_modules(repo.root, FLOOR_TODAY)
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [m["path"] for m in held] == ["labs/one", "x", "y"]
    assert floor_adoption.declare_modules(repo.root, FLOOR_TODAY) == []


@given(
    st.dictionaries(st.text(st.characters(codec="ascii", categories=["L"]), min_size=1, max_size=4), st.integers(), max_size=5), st.data()
)
def test_json_without_leaves_exactly_the_other_members(held: dict[str, int], data: st.DataObject) -> None:
    cut = data.draw(st.lists(st.sampled_from(sorted(held)), unique=True) if held else st.just(list[str]()))
    left = json.loads(replaced.json_without(json.dumps(held, indent=2), cut))
    assert left == {k: v for k, v in held.items() if k not in cut}


def test_adoption_declares_python_at_its_project_and_marks_its_bare_folders(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write("src/c/__init__.py", "")
    repo.write("src/c/data/samples.py", "x = 1\n")
    repo.write("src/c/feature/__init__.py", "")
    repo.write("src/c/feature/a.py", "x = 1\n")
    sample = "evals/x/fixtures/src/c/data/samples.py"
    repo.write(sample, "x = 1\n")
    repo.commit()
    floor_adoption.declare_modules(repo.root, FLOOR_TODAY)
    held = tomllib.loads((repo.root / ".config/blueprint.toml").read_text(encoding="utf-8"))["module"]
    assert [m["path"] for m in held] == ["."]
    assert floor_adoption.package_markers(repo.root, FLOOR_TODAY, repo.env) == ["src/c/data/__init__.py"]
    assert (repo.root / sample).read_bytes() == b"x = 1\n"
    assert not (repo.root / sample).with_name("__init__.py").exists()


_GENERATOR = (
    '\n[[tool.blueprint.gate.generated]]\nname = "g"\ncommand = "mkdir -p {out}/gen && echo new > {out}/gen/a.txt"\noutputs = ["gen"]\n'
)
_PYPROJECT = '[project]\nname = "c"\nversion = "0.1.0"\ndependencies = ["pydantic>=2.7,<3"]\n'


def test_fixtures_are_put_back_as_they_were_whatever_a_fixer_did(repo: Repo) -> None:
    repo.write("pyproject.toml", _PYPROJECT)
    repo.write("tests/fixtures/snap.py", "x=1\n")
    repo.commit()
    held = adoption_moves.protected(repo.root)
    repo.write("tests/fixtures/snap.py", "x = 1\n")
    assert adoption_moves.restore(repo.root, held) == ["tests/fixtures/snap.py"]
    assert (repo.root / "tests/fixtures/snap.py").read_text(encoding="utf-8") == "x=1\n"


def test_an_allow_entry_that_hides_nothing_is_deleted(repo: Repo) -> None:
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"*.md" = { reason = "gone" }\n')
    repo.write("a.py", "x = 1\n")
    repo.commit()
    assert adoption_moves.drop_dead_entries(repo.root) == [".config/hidden-files/allow.toml"]
    assert tomllib.loads((repo.root / ".config/hidden-files/allow.toml").read_text(encoding="utf-8")) == {"allow": {}}


def test_a_stale_generated_file_is_written_from_its_generator(repo: Repo) -> None:
    repo.write(
        "pyproject.toml",
        _PYPROJECT + _GENERATOR.replace('outputs = ["gen"]', 'outputs = ["gen", "evals/x/fixtures", "tests/fixtures"]'),
    )
    repo.write("gen/a.txt", "old\n")
    repo.write("gen/left.txt", "old\n")
    samples = ["evals/x/fixtures/a.txt", "tests/fixtures/a.txt"]
    for sample in samples:
        repo.write(sample, "old\n")
    repo.commit()
    assert sorted(adoption_moves.regenerate(repo.root)) == ["gen/a.txt", "gen/left.txt"]
    assert (repo.root / "gen/a.txt").read_text(encoding="utf-8") == "new\n"
    assert not (repo.root / "gen/left.txt").exists()
    for sample in samples:
        assert (repo.root / sample).read_bytes() == b"old\n"


def test_a_biome_negation_that_skips_hand_written_files_is_cut_and_one_for_generated_files_stays(repo: Repo) -> None:
    repo.declare_module("ui")
    repo.write("ui/biome.jsonc", '{\n  // keep\n  "files": { "includes": ["src/**", "!src/fixtures", "!src/gen"] }\n}\n')
    repo.write("ui/src/fixtures/a.json", "{}\n")
    repo.write("ui/src/gen/a.ts", "export const a = 1;\n")
    repo.write(
        "pyproject.toml",
        _PYPROJECT + '\n[[tool.blueprint.gate.generated]]\nname = "g"\ncommand = "true"\noutputs = ["ui/src/gen"]\n',
    )
    repo.write(".config/hidden-files/allow.toml", '[allow]\n"ui/src/fixtures" = { reason = "r" }\n"ui/src/gen" = { reason = "r" }\n')
    repo.commit()
    assert adoption_moves.lift_exclusions(repo.root) == ["ui/biome.jsonc"]
    assert (repo.root / "ui/biome.jsonc").read_text(encoding="utf-8") == (
        '{\n  // keep\n  "files": { "includes": ["src/**", "!src/gen"] }\n}\n'
    )


@pytest.mark.parametrize("negation", ["!", "!!"])
@pytest.mark.parametrize("pattern", [".beads", ".beads/**", "**/.beads/**"])
def test_adoption_preserves_the_task_trackers_biome_exclusion(repo: Repo, negation: str, pattern: str) -> None:
    repo.declare_module(".")
    before = json.dumps({"files": {"includes": ["**", negation + pattern, "!.beads-other/**"]}})
    repo.write("biome.json", before)
    repo.write(".config/hidden-files/allow.toml", f'[allow]\n"{pattern}" = {{ reason = "task tracker owns it" }}\n')
    adoption_moves.lift_exclusions(repo.root)
    assert (repo.root / "biome.json").read_text() == before


def test_a_fixture_is_linted_but_its_layout_is_never_judged(repo: Repo) -> None:
    js_consumer(repo)
    repo.write("package.json", '{"name":"app"}\n')
    repo.write("tests/fixtures/parity.json", '{"a":1,\n\n\n     "b":2}\n')
    repo.write("src/fixtures/parity.json", '{"a":1,\n\n\n     "b":2}\n')
    repo.write("src/fixtures/a.js", "export const a   =   1 == 2\n")
    repo.write("src/kept.json", '{"a":1,\n\n\n     "b":2}\n')
    found = node_lint.biome(repo.root, repo.root, [real_biome()], ["src", "tests"])
    assert not found.failed
    assert ("biome:format", "tests/fixtures/parity.json") not in found.lines
    assert ("biome:format", "src/fixtures/parity.json") in found.lines
    assert ("biome:format", "src/kept.json") in found.lines
    assert ("biome:suspicious/noDoubleEquals", "src/fixtures/a.js") in found.lines


def test_a_python_fixture_is_linted_but_never_formatted() -> None:
    assert code_files.laid_out(["tests/fixtures/a.py", "skills/_fixtures/b.py", "src/fixtures_loader.py"]) == [
        "skills/_fixtures/b.py",
        "src/fixtures_loader.py",
    ]


def test_adoption_freezes_an_oversize_file_and_it_only_shrinks(repo: Repo) -> None:
    repo.write("pyproject.toml", '[project]\nname = "c"\nversion = "0.1.0"\n')
    repo.write("src/c/__init__.py", "")
    repo.write("src/c/big.py", "x = 1\n" * 900)
    repo.commit()
    assert floor_adoption.freeze_sizes(repo.root, repo.env) == [".config/ratchets.json"]
    assert "900" in (repo.root / ".config/ratchets.json").read_text(encoding="utf-8")
    repo.write("src/c/big.py", "x = 1\n" * 950)
    assert floor_adoption.freeze_sizes(repo.root, repo.env) == [".config/ratchets.json"]
    assert "900" in (repo.root / ".config/ratchets.json").read_text(encoding="utf-8")


def test_the_shipped_biome_floor_is_stable_under_its_own_formatter(repo: Repo) -> None:
    before = floor.bases()["biome.base.json"]
    repo.write("biome.json", before)
    done = subprocess.run(
        ["biome", "format", "--stdin-file-path=biome.base.json"],
        input=before,
        cwd=repo.root,
        env=repo.env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout == before


def test_adoption_announces_the_step_before_it_can_time_out(
    repo: Repo, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _consumer(repo)
    read = Path.read_text

    def hanging(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
        if path == repo.root / "pyproject.toml":
            assert "adopt: extend configs ..." in capsys.readouterr().err
            command = "extend configs"
            raise subprocess.TimeoutExpired(command, 300)
        return read(path, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", hanging)
    with pytest.raises(subprocess.TimeoutExpired):
        floor_adoption.run(repo.root, FLOOR_TODAY, {})


@pytest.mark.parametrize("module", [".", "ui", None])
def test_adoption_never_formats_or_strips_rendered_files(repo: Repo, module: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if module is not None:
        prefix = "" if module == "." else f"{module}/"
        repo.write(f"{prefix}package.json", '{"name":"app"}')
        repo.write(f"{prefix}pnpm-lock.yaml", "lockfileVersion: '9.0'\n")
        repo.write(f"{prefix}biome.json", "{}")
        repo.declare_module(module)
        (repo.root / prefix / "node_modules").mkdir()
    repo.write("loose.js", "// authored\nexport const answer = 42;\n")
    rendered = {"biome.base.json": '{"formatter":{"lineWidth":140}}\n', "helper.js": "// rendered\nexport {};\n"}
    for name, text in rendered.items():
        repo.write(f".config/blueprint/{name}", text)
    calls: list[list[str]] = []

    original = subprocess.run

    def record_call(argv: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        if argv[0] == "git":
            return original(argv, cwd=str(options["cwd"]), capture_output=True, check=False, timeout=120)
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    monkeypatch.setattr(subprocess, "Popen", popen_from_run(record_call))
    assert floor_adoption.fix_javascript(repo.root) == ""
    comment_ban.fix(repo.root, comment_sources.code(repo.root), records_published=True)
    for name, text in rendered.items():
        assert (repo.root / ".config/blueprint" / name).read_text() == text
    assert calls
    assert not any(".config/blueprint/" in arg for call in calls for arg in call)


def test_node_loader_dependencies_are_installed_before_rendering(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.write("frontend/package.json", '{"name":"frontend"}')
    repo.write("frontend/pnpm-lock.yaml", "")
    repo.write("frontend/vitest.config.ts", "export default {test:{coverage:{thresholds:{lines:90}}}};")
    marker = repo.root / "frontend/installed"
    repo.write_executable("../bin/pnpm", '#!/bin/sh\nprintf "%s\\n" "$*" > installed\nmkdir node_modules\n')
    monkeypatch.setenv("PATH", repo.env["PATH"])
    assert floor_adoption.install_configuration_loaders(repo.root) == ""
    assert not marker.exists()
    repo.write("frontend/vitest.config.ts", "export default defineConfig({plugins:[plugin()]});")
    assert floor_adoption.install_configuration_loaders(repo.root) == ""
    assert marker.read_text().strip() == "install --frozen-lockfile"
    marker.unlink()
    assert floor_adoption.install_configuration_loaders(repo.root) == ""
    assert not marker.exists()
